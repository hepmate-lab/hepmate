import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate import i18n
from hepmate.i18n import t

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ROOT / "hepmate" / "locales"
ph = lambda s: sorted(re.findall(r"\{(\d+)[^}]*\}", s))


def run(*args, env=None, cwd=None):
    import os
    e = {**os.environ, **(env or {})}
    e.pop("HEPMATE_LANG", None) if not (env and "HEPMATE_LANG" in env) else None
    return subprocess.run([sys.executable, "-m", "hepmate", *args], capture_output=True, text=True, encoding="utf-8", cwd=cwd or ROOT, env=e)


def test_normalize():
    n = i18n.normalize
    assert n("es_ES.UTF-8") == "es" and n("zh-CN") == "zh" and n("Deutsch") == "de" and n("FR") == "fr"
    assert n("it_IT.UTF-8") == "it" and n("Italiano") == "it" and n("italian") == "it"
    assert n("ja_JP.UTF-8") == "ja" and n("日本語") == "ja" and n("japanese") == "ja"
    assert n("xx") is None and n(None) is None and n("") is None


def test_fallback_to_english_and_formatting():
    i18n.set_language("en")
    assert t("Log: {0}", "a.log") == "Log: a.log"
    i18n.set_language("es")
    assert t("hepmate all · {0}", "M") == "hepmate all · M"            # identical in every language
    assert t("  Summary: {0}", "x") == "  Resumen: x"
    assert t("this key is not in any catalog {0}", 1) == "this key is not in any catalog 1"
    assert i18n.set_language("klingon") == "en"


@pytest.mark.parametrize("lang", ["es", "de", "fr", "it", "ja", "zh"])
def test_catalogs_keep_placeholders(lang):
    cat = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    assert len(cat) > 350
    for k, v in cat.items():
        assert ph(k) == ph(v), (lang, k, v)
        assert k.count("{{") == v.count("{{")
        v.format(*range(8))                                          # valid format string


def test_every_key_used_in_code_is_translated():
    """Each t()/tr() key of the source has an entry in every catalog (unless the text is the same in that language)."""
    import ast
    keys = set()
    for f in list((ROOT / "hepmate").glob("*.py")) + list((ROOT / "hepmate" / "steps").glob("*.py")) \
            + list((ROOT / "hepmate" / "agent").glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("t", "tr") and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) and n.args[0].value.strip():
                keys.add(n.args[0].value)
    assert len(keys) > 400
    for lang in ("es", "de", "fr", "it", "ja", "zh"):
        cat = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
        missing = sorted(k for k in keys if k not in cat)
        # identical-to-English entries are dropped from the catalogs; they must be short technical labels
        assert len(missing) < 40, (lang, missing[:5])


def test_language_priority(tmp_path, monkeypatch):
    (tmp_path / "workspace.yaml").write_text("language: de\n", encoding="utf-8")
    monkeypatch.delenv("HEPMATE_LANG")
    assert i18n.resolve(None, tmp_path) == "de"                       # workspace.yaml
    assert i18n.resolve(None, None) == "en"                           # default
    monkeypatch.setenv("HEPMATE_LANG", "fr")                            # environment beats workspace
    assert i18n.resolve(None, tmp_path) == "fr"
    assert i18n.resolve("zh", tmp_path) == "zh"                        # --lang beats environment
    assert i18n.workspace_language(tmp_path) == "de"
    assert i18n.workspace_language(tmp_path / "nope") is None


def test_cli_help_in_every_language():
    out = {l: run("--lang", l, "doctor", "--help", env={"HEPMATE_LANG": "en"}).stdout for l in ("en", "es", "de", "fr", "it", "ja", "zh")}
    assert "Checks that the programs" in out["en"]
    assert "Comprueba que los programas" in out["es"]
    assert "Prüft, ob die Programme" in out["de"]
    assert "Vérifie que les programmes" in out["fr"]
    assert "Controlla che i programmi" in out["it"]
    assert "チェーンのプログラム" in out["ja"]
    assert "检查流程中的程序" in out["zh"]


def test_default_is_english_and_env_and_workspace(tmp_path):
    p = subprocess.run([sys.executable, "-m", "hepmate", "doctor", "--help"], capture_output=True, text=True, encoding="utf-8", cwd=tmp_path,
                       env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT)})
    assert "Checks that the programs" in p.stdout
    p = subprocess.run([sys.executable, "-m", "hepmate", "doctor", "--help"], capture_output=True, text=True, encoding="utf-8", cwd=tmp_path,
                       env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT), "HEPMATE_LANG": "fr"})
    assert "Vérifie que les programmes" in p.stdout
    (tmp_path / "workspace.yaml").write_text("language: es\n", encoding="utf-8")
    p = subprocess.run([sys.executable, "-m", "hepmate", "doctor", "--help"], capture_output=True, text=True, cwd=tmp_path,
                       env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT)})
    assert "Comprueba que los programas" in p.stdout


def test_unknown_language_is_an_error():
    p = run("--lang", "xx", "doctor")
    assert p.returncode != 0 and "unknown language" in (p.stderr + p.stdout)


def test_command_reference_is_in_sync():
    """docs/commands.md must list every option of every subcommand (regenerate with docs/generate_reference.py)."""
    import os
    text = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    env = {**os.environ, "HEPMATE_LANG": "en", "PYTHONPATH": str(ROOT)}
    for cmd in ("init", "doctor", "selftest", "all", "sarah", "spheno", "micromegas", "madgraph", "matchete",
                "dsixtools", "flavio", "smelli", "compare", "potential", "rge", "chat"):
        out = subprocess.run([sys.executable, "-m", "hepmate", cmd, "--help"], capture_output=True, text=True, encoding="utf-8",
                             cwd=ROOT, env=env).stdout
        for opt in set(re.findall(r"--[a-z][a-z0-9-]+", out)):
            assert opt in text, f"{opt} of 'hepmate {cmd}' missing in docs/commands.md: run docs/generate_reference.py"


def test_cite_command(tmp_path):
    p = run("cite", "--lang", "en")
    assert p.returncode == 0 and "Please cite:" in p.stdout and "arXiv:2212.04510" in p.stdout
    p = run("cite", "--bibtex")
    assert p.stdout.count("@") >= 15 and "@misc{hepmate" in p.stdout and "eprint = {1704.04504}" in p.stdout
    import json as _j
    d = _j.loads(run("cite", "--json").stdout)
    assert "sarah4" in d["references"] and d["hepmate"]["license"] == "MIT" and "smelli" in d["steps"]
    assert "Por favor, cita:" in run("cite", "--lang", "es").stdout
