"""hepmate scan --method list --from FILE.csv: the points of a file of the user."""
import json
import stat
import types
from pathlib import Path

import pytest

from hepmate import load_model
from hepmate import scan as sc
from hepmate import slha
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


@pytest.fixture(autouse=True)
def _english_ui(_spanish_ui, monkeypatch):
    """The tests match English words (also of the command line, which reads HEPMATE_LANG)."""
    from hepmate import i18n
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")
    yield


# ------------------------------------------------------------------ reading the file
def test_read_points_formats(tmp_path):
    f = tmp_path / "p.csv"
    f.write_text('﻿# my points\nlambda5,"y_N[1,2]",minpar.6\n\n1e-10, 0.5, 2.5e7\n# a comment\n2.0D-10,-0.25,3e7\n',
                 encoding="utf-8")
    params, pts, digest = sc.read_points(f)
    assert [p.name for p in params] == ["lambda5", "y_N[1,2]", "MINPAR.6"]
    assert pts == [{"lambda5": 1e-10, "y_N[1,2]": 0.5, "MINPAR.6": 2.5e7},
                   {"lambda5": 2e-10, "y_N[1,2]": -0.25, "MINPAR.6": 3e7}]
    assert (params[0].lo, params[0].hi, params[0].as_dict()["scale"]) == (1e-10, 2e-10, "list")
    # the same numbers written otherwise (';' and CRLF, 0.0000000001): the same digest; another number: another one
    g = tmp_path / "q.csv"
    g.write_bytes(b"lambda5;y_N[1,2];MINPAR.6\r\n0.0000000001;0.50;25000000\r\n2e-10;-0.25;3.0e7\r\n")
    assert sc.read_points(g)[2] == digest
    g.write_text("lambda5\ty_N[1,2]\tMINPAR.6\n1e-10\t0.5\t2.5e7\n2e-10\t-0.26\t3e7\n", encoding="utf-8")
    assert sc.read_points(g)[2] != digest
    one = tmp_path / "one.csv"
    one.write_text("lambda5\n3e-10\n", encoding="utf-8")                                # one point: lo == hi is fine
    assert sc.read_points(one)[0][0].as_dict()["min"] == 3e-10


@pytest.mark.parametrize("text, words", [
    ("", "no header"),
    ("# only a comment\n", "no header"),
    ("lambda5,mu_eta2\n", "no points"),
    ("lambda5,mu_eta2\n1e-10\n", "line 2: 1 values for 2 columns"),
    ("lambda5;mu_eta2\n1e-10;2,5e7\n", "is not a number"),                  # a decimal comma
    ("lambda5,mu_eta2\n1e-10,\n", "is not a number"),                       # an empty cell
    ("lambda5,mu_eta2\n1e-10,nan\n", "is not a number"),
    ("lambda5,lambda5\n1,2\n", "appears twice"),
    ("lambda5,,mu_eta2\n1,2,3\n", "empty name"),
    ("y_N[1,2],lambda5\n1,2,3\n", "cut by the separator"),
    ("lambda 5\n1\n", "Bad parameter name"),
])
def test_read_points_errors(tmp_path, text, words):
    f = tmp_path / "p.csv"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=words):
        sc.read_points(f)
    with pytest.raises(ValueError, match="not found"):
        sc.read_points(tmp_path / "nope.csv")


def test_two_names_of_one_parameter_are_refused():
    model = load_model(str(SCOTO))
    for names in (["M_N[1]", "M_N[1,1]"], ["lambda5", "MINPAR.5"]):
        with pytest.raises(ValueError, match="same parameter"):
            sc.check_names(model, [sc.Param(n, 0, 1, listed=True) for n in names])
    sc.check_names(model, [sc.Param(n, 0, 1) for n in ("M_N[1]", "M_N[2]", "lambda5")])
    with pytest.raises(ValueError, match="file"):
        sc.sample([sc.Param("lambda5", 0, 1)], 3, "list")


def test_screening_takes_its_reference_points_from_the_list():
    seen = []

    class Fake:
        jobs = 1
        chain = types.SimpleNamespace(all_sectors=lambda: ["lfv", "ewpt"], sectors=None)

        def __call__(self, values, tag="x", sectors=None):
            seen.append(values)
            return "ok", {"eft_valid": 1.0, "dlogL:lfv": values["a"], "dlogL:ewpt": 0.0}, {}
    pts = [{"a": float(k)} for k in range(10)]
    params = [sc.Param("a", 0, 9, listed=True)]
    r = sc.Evaluator.screen(Fake(), params, 4, seed=3, threshold=0.5, candidates=["lfv", "ewpt"], points=pts)
    assert r["points"] == 4 and len(seen) == 4 and all(v in pts for v in seen)
    first = list(seen)
    seen.clear()
    sc.Evaluator.screen(Fake(), params, 4, seed=3, threshold=0.5, candidates=["lfv", "ewpt"], points=pts)
    assert seen == first                                                  # the seed chooses them
    seen.clear()
    r = sc.Evaluator.screen(Fake(), params, 20, seed=3, threshold=0.5, candidates=["lfv", "ewpt"], points=pts[:3])
    assert r["points"] == 3 and seen == pts[:3]                           # fewer points than asked: all of them


# ------------------------------------------------------------------ the command with a fake SPheno
FAKE = ("#!/bin/sh\nexport LC_ALL=C\n"
        "cp \"$1\" \"$(dirname \"$2\")/sent.in\"\n"
        "v=$(awk '/^Block MINPAR/{f=1;next} /^Block/{f=0} f&&$1==5{print $2}' \"$1\")\n"
        "u=$(awk '/^Block MINPAR/{f=1;next} /^Block/{f=0} f&&$1==6{print $2}' \"$1\")\n"
        "printf 'Block MASS\\n 25 1.25E+02 # hh_1\\n 1001 %s # etR\\n 1002 %s # etI\\n' "
        "\"$(awk \"BEGIN{print $v*1e12}\")\" \"$(awk \"BEGIN{print $u}\")\" > \"$2\"\n")


@pytest.fixture
def ws(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(
        "Block MODSEL\n 1 1\nBlock MINPAR\n 5 8.0E-11 # lambda5Input\n 6 1.0E+00 # mEt2Input\n", encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    return Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")


@pytest.mark.posix_shell
def test_list_scan_end_to_end(ws, tmp_path, monkeypatch, capsys):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    f = tmp_path / "pts.csv"
    f.write_text('lambda5,"M_N[1]"\n1e-10,500\n3e-10,600\n2e-10,700\n', encoding="utf-8")
    rc = hm.main(["scan", str(SCOTO), "--method", "list", "--from", str(f), "--point", "tev", "--label", "l1", "--json"])
    cap = capsys.readouterr()
    assert rc == 0, cap.err
    out = json.loads(cap.out)
    assert (out["points"], out["ok"]) == (3, 3)
    folder = ws.root / "results" / "ScotogenicHM" / "scan" / "l1"
    cfg = json.loads((folder / "scan.json").read_text(encoding="utf-8"))
    assert cfg["method"] == "list" and cfg["points_file"] == str(f) and len(cfg["points_sha256"]) == 16
    rows = sc.read_rows(folder / "points.jsonl")
    assert [r["params"] for r in rows] == [{"lambda5": 1e-10, "M_N[1]": 500.0}, {"lambda5": 3e-10, "M_N[1]": 600.0},
                                           {"lambda5": 2e-10, "M_N[1]": 700.0}]      # index = row of the file
    assert [round(r["obs"]["m(etR)"]) for r in rows] == [100, 300, 200]
    assert {r["obs"]["m(etI)"] for r in rows} == {2.5e7}                  # mu_eta2 is not in the file: from 'tev'
    # the fake writes sent.in next to the spectrum it was given: the work folder, or SPheno's folder when the path is
    # longer than SPheno's 120 characters (run_spheno then passes a short name there; it depends on tmp_path)
    sent_files = [folder / "work" / "sent.in", folder / "work" / "spheno" / "sent.in"]
    sent = slha.parse(next(f for f in sent_files if f.is_file()).read_text(encoding="utf-8")).blocks
    assert sent["MNIN"][(1, 1)] == 700 and sent["MNIN"][(3, 3)] == 3000  # the last row; M_N[3] from 'tev'
    assert (folder / "points.csv").read_text(encoding="utf-8").startswith("index,lambda5,M_N[1],status")
    # --from alone means --method list; --points takes the first rows
    assert hm.main(["scan", str(SCOTO), "--from", str(f), "--points", "2", "--label", "l2", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["points"] == 2
    # the YAML block: scan.from, relative to the YAML
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + "\nscan:\n  method: list\n  from: pts.csv\n  points: 100\n", encoding="utf-8")
    assert hm.main(["scan", str(spec), "--label", "l3", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["points"] == 3              # scan.points does not apply to a list


@pytest.mark.posix_shell
@pytest.mark.parametrize("args, words", [
    (["--method", "list"], "needs the file"),
    (["--method", "lhs", "--from", "{f}"], "--from goes with --method list"),
    (["--from", "{f}", "--param", "lambda5=1e-11:1e-9"], "--param does not go"),
    (["--from", "{f}", "--points", "9"], "the file has 3 points"),
    (["--from", "{bad}"], "Unknown parameter"),
    (["--from", "{dup}"], "same parameter"),
])
def test_list_scan_errors_before_any_point(ws, tmp_path, monkeypatch, capsys, args, words):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    f, bad, dup = tmp_path / "pts.csv", tmp_path / "bad.csv", tmp_path / "dup.csv"
    f.write_text("lambda5\n1e-10\n2e-10\n3e-10\n", encoding="utf-8")
    bad.write_text("lambda5,nothere\n1e-10,1\n", encoding="utf-8")
    dup.write_text('"M_N[1]","M_N[1,1]"\n1,1\n', encoding="utf-8")
    args = [x.format(f=f, bad=bad, dup=dup) for x in args]
    rc = hm.main(["scan", str(SCOTO), *args, "--label", "e"])
    assert rc == 2 and words in capsys.readouterr().err
    assert not (ws.root / "results" / "ScotogenicHM" / "scan" / "e").exists()     # nothing was evaluated


@pytest.mark.posix_shell
def test_list_scan_resume_follows_the_content_of_the_file(ws, tmp_path, monkeypatch, capsys):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    f = tmp_path / "pts.csv"
    f.write_text("lambda5\n1e-10\n2e-10\n3e-10\n", encoding="utf-8")
    assert hm.main(["scan", str(SCOTO), "--from", str(f), "--label", "r", "--max-time", "0", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["done"] < 3
    g = tmp_path / "moved.csv"                                       # the same points, written otherwise elsewhere
    g.write_bytes(b"# moved\r\nlambda5\r\n0.0000000001\r\n2.0e-10\r\n3E-10\r\n")
    assert hm.main(["scan", str(SCOTO), "--from", str(g), "--label", "r", "--resume", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["done"], out["ok"]) == (3, 3)
    g.write_text("lambda5\n1e-10\n2e-10\n4e-10\n", encoding="utf-8")                    # another point: another configuration
    assert hm.main(["scan", str(SCOTO), "--from", str(g), "--label", "r", "--resume"]) == 3
    assert "another configuration" in capsys.readouterr().err
