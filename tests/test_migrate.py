"""English folder names (models/, results/), the old Spanish names still read, and `hepmate migrate`."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from hepmate import migrate
from hepmate.i18n import set_language
from hepmate.scan import config_hash
from hepmate.workspace import LAYOUT, create_workspace, load_workspace, models_dir, results_dir

REPO = Path(__file__).resolve().parents[1]
SCOTO = REPO / "examples" / "scotogenic.yaml"


def _cli(args, cwd):
    e = dict(os.environ, PYTHONPATH=str(REPO))
    e.pop("HEPMATE_LANG", None)
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=cwd, env=e, capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL)


@pytest.fixture(autouse=True)
def english():
    set_language("en")
    yield
    set_language("en")


def _old_folder(tmp_path):
    """A work folder as made before 28 Nov 2026: modelos/, resultados/, a legacy eft/ folder, stored paths."""
    root = tmp_path / "w"
    for d in ("tools", "modelos", "resultados/Scoto/eft", "resultados/Scoto/spheno", "resultados/Scoto/scan/s1",
              ".hepmate-assistant/conversations"):
        (root / d).mkdir(parents=True)
    (root / "workspace.yaml").write_text("wolframscript: wolframscript\nlanguage: en\n", encoding="utf-8")
    (root / "modelos" / "scoto.yaml").write_text(SCOTO.read_text(encoding="utf-8"), encoding="utf-8")
    res = root / "resultados" / "Scoto"
    (res / "eft" / "summary.json").write_text(json.dumps({"coefficients": 3}), encoding="utf-8")
    (res / "spheno" / "summary.json").write_text(json.dumps(
        {"spectrum": str(root / "resultados" / "Scoto" / "spheno" / "SPheno.spc.Scoto"),
         "input": "resultados/Scoto/spheno/LesHouches.in", "other": "/elsewhere/modelos/x.yaml",
         "text": "see modelos/scoto.yaml and mymodelos/x"}), encoding="utf-8")
    (res / "runs.json").write_text(json.dumps(
        {"stages": {"spheno": {"command": "spheno", "spec": "modelos/scoto.yaml",
                               "args": ["--run", "--out", "resultados/Scoto/spheno"]},
                    "matchete": {"where": "resultados/Scoto/eft"}}}), encoding="utf-8")
    cfg = {"model": "Scoto", "spec": "modelos/scoto.yaml", "label": "s1", "points_total": 4, "seed": 1}
    h = config_hash({k: v for k, v in cfg.items() if k != "label"})
    (res / "scan" / "s1" / "scan.json").write_text(json.dumps({**cfg, "hash": h}), encoding="utf-8")
    conv = {"title": "x", "model_file": "modelos/scoto.yaml",
            "messages": [{"role": "user", "content": "run modelos/scoto.yaml"}]}
    (root / ".hepmate-assistant" / "conversations" / "c1.json").write_text(json.dumps(conv), encoding="utf-8")
    return root


def test_new_folder_has_english_names_and_layout(tmp_path):
    root = tmp_path / "n"
    assert create_workspace(root)
    assert (root / "models").is_dir() and (root / "results").is_dir() and not (root / "modelos").exists()
    assert yaml.safe_load((root / "workspace.yaml").read_text(encoding="utf-8"))["layout"] == LAYOUT
    ws = load_workspace(root)
    assert ws.models_dir == root.resolve() / "models" and ws.results("M", "spheno") == root.resolve() / "results/M/spheno"
    assert not migrate.needs_migration(root)


def test_old_names_are_still_used(tmp_path):
    root = _old_folder(tmp_path)
    ws = load_workspace(root)
    assert models_dir(root).name == "modelos" and results_dir(root).name == "resultados"
    assert ws.results("Scoto", "matchete") == root.resolve() / "resultados" / "Scoto" / "eft"
    create_workspace(root)                                   # an older folder keeps its names
    assert not (root / "models").exists() and not (root / "results").exists()
    from hepmate.agent.files import FREE, READ_ONLY, WorkFolder
    wf = WorkFolder(root)
    assert wf.zone("modelos/new.yaml") == FREE and wf.zone("resultados/Scoto/x") == READ_ONLY
    from hepmate.agent import prompt, session
    assert session.model_files(root) == ["modelos/scoto.yaml"]
    text = prompt.build(root)
    assert "Models in modelos/: scoto.yaml" in text and "hepmate migrate" in text
    from hepmate import doctor
    rows = {r["name"]: r for r in doctor.collect(ws, deep=False)}
    assert rows["work folder layout"]["status"] == "warning" and "hepmate migrate" in rows["work folder layout"]["detail"]


def test_migrate(tmp_path):
    root = _old_folder(tmp_path)
    p = migrate.pending(root)
    assert p["layout"] == 1 and p["moves"] == [("resultados/Scoto/eft", "resultados/Scoto/matchete"),
                                               ("modelos", "models"), ("resultados", "results")]
    r = _cli(["migrate"], root)                              # only a list
    assert r.returncode == 0 and "modelos/ → models/" in r.stdout and "--yes" in r.stdout
    assert (root / "modelos").is_dir()
    r = _cli(["migrate", "--yes"], root / "modelos")         # from a subfolder that is about to move
    assert r.returncode == 0, r.stderr
    assert not (root / "modelos").exists() and not (root / "resultados").exists()
    assert (root / "models" / "scoto.yaml").is_file()
    res = root / "results" / "Scoto"
    assert (res / "matchete" / "summary.json").is_file() and not (res / "eft").exists()
    sp = json.loads((res / "spheno" / "summary.json").read_text(encoding="utf-8"))
    assert sp["spectrum"] == str(root / "results" / "Scoto" / "spheno" / "SPheno.spc.Scoto")
    assert sp["input"] == "results/Scoto/spheno/LesHouches.in"
    assert sp["other"] == "/elsewhere/modelos/x.yaml"         # outside the work folder: untouched
    assert sp["text"] == "see models/scoto.yaml and mymodelos/x"
    runs = json.loads((res / "runs.json").read_text(encoding="utf-8"))
    assert runs["stages"]["spheno"]["spec"] == "models/scoto.yaml"
    assert runs["stages"]["spheno"]["args"] == ["--run", "--out", "results/Scoto/spheno"]
    assert runs["stages"]["matchete"]["where"] == "results/Scoto/matchete"
    scan = json.loads((res / "scan" / "s1" / "scan.json").read_text(encoding="utf-8"))
    assert scan["spec"] == "models/scoto.yaml"
    assert scan["hash"] == config_hash({k: v for k, v in scan.items() if k not in ("label", "hash")})
    conv = json.loads((root / ".hepmate-assistant" / "conversations" / "c1.json").read_text(encoding="utf-8"))
    assert conv["model_file"] == "models/scoto.yaml" and conv["messages"][0]["content"] == "run modelos/scoto.yaml"
    cfg = yaml.safe_load((root / "workspace.yaml").read_text(encoding="utf-8"))
    assert cfg["layout"] == LAYOUT and cfg["language"] == "en"
    assert not migrate.needs_migration(root)
    r = _cli(["migrate", "--yes"], root)
    assert r.returncode == 0 and "already" in r.stdout


def test_migrate_resume_scan_after_rename(tmp_path):
    """A scan started with modelos/... resumes with models/... after the migration (same hash)."""
    root = _old_folder(tmp_path)
    old = json.loads((root / "resultados/Scoto/scan/s1/scan.json").read_text(encoding="utf-8"))
    migrate.apply(root)
    new = json.loads((root / "results/Scoto/scan/s1/scan.json").read_text(encoding="utf-8"))
    cfg_now = {k: v for k, v in old.items() if k not in ("hash",)}
    cfg_now["spec"] = "models/scoto.yaml"                     # what the command computes with the new path
    assert new["hash"] == config_hash({k: v for k, v in cfg_now.items() if k != "label"})


def test_migrate_refuses_both_names(tmp_path):
    root = _old_folder(tmp_path)
    (root / "models").mkdir()
    (root / "models" / "other.yaml").write_text("name: o\n", encoding="utf-8")
    rep = migrate.apply(root)
    assert not rep["done"] and rep["problems"] and (root / "modelos").is_dir()
    assert not (root / "resultados" / "Scoto" / "matchete").exists()      # nothing moved at all
    r = _cli(["migrate", "--yes"], root)
    assert r.returncode == 1 and "by hand" in r.stderr
    (root / "models" / "other.yaml").unlink()                # an empty models/ is fine
    assert migrate.apply(root)["done"] and (root / "models" / "scoto.yaml").is_file()


def test_only_skip_english_and_spanish_names():
    from hepmate.extras import selected_keys
    assert selected_keys(["symmetries", "potential"]) == selected_keys(["simetrias", "potencial"]) \
        == {"residual", "bfb", "unitarity"}
    assert selected_keys(None, ["discretas"]) == selected_keys(None, ["discrete"])
    with pytest.raises(ValueError):
        selected_keys(["symetries"])


def test_update_offers_migration(tmp_path, monkeypatch):
    from hepmate import installer
    root = _old_folder(tmp_path)
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(tmp_path / "config"))
    installer.save_record({"folders": {str(root.resolve()): {"targets": ["claude"], "language": "es"}}})
    out = []
    installer._offer_migration(str(root.resolve()), out.append, inp=lambda q: "n")   # no terminal in pytest
    assert any("modelos/ → models/" in x for x in out) and any("migrate --yes" in x for x in out)
    assert (root / "modelos").is_dir()
    monkeypatch.setattr(installer, "stdin_is_terminal", lambda: True)
    out = []
    installer._offer_migration(str(root.resolve()), out.append, inp=lambda q: "y")
    assert (root / "models" / "scoto.yaml").is_file() and any("layout 2" in x for x in out)
