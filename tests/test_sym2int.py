"""The sym2int step, with a fake wolframscript that answers with the real output of Sym2Int 2.3 recorded on the
user's computer on 5 Dec 2026 (tests/sym2int_fakes.py). The real Sym2Int has not run in these tests."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate.spec import load_model
from hepmate.steps import sym2int as si

from sym2int_fakes import make_install, make_wolframscript, recorded

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def run(*args, cwd, env=None):
    e = {**os.environ, "PYTHONPATH": str(ROOT), "HEPMATE_LANG": "en", **(env or {})}
    return subprocess.run([sys.executable, "-m", "hepmate", *map(str, args)], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", env=e)


def _rows(out):
    d = json.loads(out)
    return {x["name"]: x for x in (d["checks"] if isinstance(d, dict) else d)}


def analyse(model, key, max_dim):
    return si.analyse(load_model(EX / f"{model}.yaml"), si.parse_result(recorded(key)), max_dim)


# ----------------------------------------------------------------------------- input
def test_input_of_the_model():
    m = load_model(EX / "scotogenic.yaml")
    text = si.model_text(m)
    assert text.startswith("gaugeGroup[hmModel] ^= {SU3, SU2, U1};\nfields[hmModel] ^= {\n")
    assert '{"uc", {{0, 1}, {0}, -2/3}, "L", "C", 3}' in text        # anti-triplet as Dynkin labels
    assert '{"eta", {{0, 0}, {1}, 1/2}, "S", "C", 1}};' in text
    assert "Z2" not in text                                          # global symmetries are applied afterwards
    dm7 = si.model_text(load_model(EX / "dm7.yaml"))
    assert '{"phi", {{0, 0}, {6}, 0}, "S", "R", 1}' in dm7          # a real 7-plet
    darkbs = si.model_text(load_model(EX / "darkbs.yaml"))
    assert "{SU3, SU2, U1, U1}" in darkbs and '{"Chi", {{0, 0}, {0}, 0, -1}, "S", "C", 1}' in darkbs
    rdk = si.model_text(load_model(EX / "rdk.yaml"))
    assert "{SU3, SU2, SU2, U1}" in rdk and '{"Phi", {{0, 0}, {1}, {1}, 0}, "S", "R", 1}' in rdk
    script = si.script_text("/w/tools/Sym2Int", m, 5, "/w/r/raw.json")
    w = Path("/w").resolve().as_posix()                 # "D:/w" on Windows
    assert f'PrependTo[$Path, "{w}/tools/Sym2Int"];' in script
    assert f'Get["{w}/tools/Sym2Int/Sym2Int/Sym2Int.m"]' in script and "MaxOrder -> 5" in script
    assert f'Export["{w}/r/raw.json"' in script and "Verbose -> False" in script
    assert si.dynkin((2, 1, 0)) == [1, 1] and si.dynkin((6, 0)) == [6]


def test_reading_the_result():
    raw = si.parse_result(recorded("sm_d4"))
    assert raw[0][:6] == [1, [-6, 6], 2, True, 1, 1] and raw[4][7] == [[[1, 2], [3, 4]], [[[[2], [2]], 1]]]
    with pytest.raises(ValueError):
        si.parse_result("{1, Sqrt[2]}")
    with pytest.raises(ValueError):
        si.parse_result("GenerateListOfCouplings")


# ----------------------------------------------------------------------------- the analysis (real output)
def test_scotogenic_agrees_with_check():
    a = analyse("scotogenic", "scotogenic_d4", 4)
    ops = a["operators"]
    assert len(ops) == 18 and a["n_removed_by_globals"] == 7 and a["globals_filtered"] == ["Z2"]
    broken = {o["name"] for o in ops if not o["allowed"]}
    assert {"eta* H", "L H N", "Q uc eta", "eta* Q dc"} <= broken and all(o["broken"] == ["Z2"] for o in ops
                                                                          if not o["allowed"])
    c = a["comparison"]
    assert c["agrees"] and c["n_types"] == c["n_types_check"] == 11 and not c["count_differs"]
    assert a["missing"] == {"missing": [], "fewer": []}
    nn = next(o for o in ops if o["name"] == "N N")
    assert (nn["n_operators"], nn["n_real"], nn["contractions"], nn["repeated"]) == (6, 12, 1, ["N"])
    hh = next(o for o in ops if o["name"] == "eta* H* H eta")                     # (H†H)(η†η) and (H†η)(η†H)
    assert hh["self_conjugate"] and hh["contractions"] == 2
    assert a["statistics"]["4"] == {"types": 8, "real_parameters": 78, "types_D_F": 0, "real_parameters_D_F": 0}


def test_dimension_five_and_field_strengths():
    a = analyse("scotogenic", "scotogenic_d5", 5)
    # the comparison with check and the missing terms stop at dimension 4; the rest is only listed
    assert a["check_dim"] == 4 and a["comparison"]["agrees"] and a["comparison"]["n_types"] == 11
    assert a["missing"] == {"missing": [], "fewer": []}
    fs = [o for o in a["operators"] if o["kind"] != "plain"]
    assert [o["name"] for o in fs] == ["N N F(U1Y)"] and fs[0]["n_operators"] == 3     # antisymmetric in flavour
    assert {"L L H H", "L L eta eta", "H* H N N"} <= {o["name"] for o in a["operators"] if o["dim"] == 5}
    # compared above dimension 4 as well, the two codes agree (as found on 5 Dec 2026)
    m = load_model(EX / "scotogenic.yaml")
    assert si.compare(m, a["operators"], 5)["agrees"]


def test_standard_model_dimension_six():
    """3045 real parameters at dimension 6 with three flavours (2499 conserving B and 546 violating it)."""
    a = analyse("sm", "sm_d6", 6)
    st = a["statistics"]
    assert st["6"]["real_parameters"] + st["6"]["real_parameters_D_F"] == 3045
    assert st["4"]["real_parameters"] == 55 and st["5"]["real_parameters"] == 12        # Yukawas + λ; Weinberg
    assert a["comparison"]["agrees"] and a["comparison"]["n_types"] == 5         # up to dimension 4
    c = si.compare(load_model(EX / "sm.yaml"), a["operators"], 6)             # all of it, as on 5 Dec 2026
    assert c["agrees"] and c["types_compared_only"] == 22                 # four-fermion types: Lorentz not counted
    lqqq = next(o for o in a["operators"] if o.get("content") == [["L", False]] + [["Q", False]] * 3)
    assert lqqq["contractions"] == 4                                       # check counts 2 (no Lorentz)


@pytest.mark.parametrize("model", ["sm", "darkbs", "dm7", "rdk", "m533", "scoto_triplet"])
def test_the_other_examples_agree(model):
    a = analyse(model, f"{model}_d4", 4)
    assert a["comparison"]["agrees"], a["comparison"]


def test_missing_terms_and_contractions():
    a = analyse("m533", "m533_d4", 4)
    fewer = {x["operator"]: (x["declared"], x["contractions"]) for x in a["missing"]["fewer"]}
    assert fewer == {"DeltaS* DeltaS* DeltaS DeltaS": (1, 2), "DeltaS* Phi* Phi DeltaS": (1, 2),
                     "DeltaS* H* H DeltaS": (1, 2)}
    m = load_model(EX / "scotogenic.yaml")
    m.declared = [t for t in m.declared if t["coupling"] != "lambda5"]
    a = si.analyse(m, si.parse_result(recorded("scotogenic_d4")), 4)
    assert [x["operator"] for x in a["missing"]["missing"]] == ["eta* eta* H H"]


def test_a_difference_is_reported():
    m = load_model(EX / "scotogenic.yaml")
    raw = si.parse_result(recorded("scotogenic_d4"))
    raw = [e for e in raw if e[1] != [-8, -6, 6, 8]]                       # drop (H†H)(η†η)
    raw[1][7][1][0][1] = 2                                                 # η†η: two contractions
    c = si.analyse(m, raw, 4)["comparison"]
    assert not c["agrees"] and c["only_check"] == ["H H* eta eta*"]
    assert c["count_differs"] == [{"operator": "eta eta*", "check": 1, "sym2int": 2, "approximate_in_check": False}]
    md = si.markdown(dict(model="X", max_dim=4, versions={}, **si.analyse(m, raw, 4)))
    assert "Differs" in md and "Only in check: `H H* eta eta*`" in md


# ----------------------------------------------------------------------------- the copy
def test_install_copy(tmp_path):
    s2i = make_install(tmp_path / "Applications")
    assert si.find_parts(s2i) == (s2i, tmp_path / "Applications" / "GroupMath")
    assert si.find_parts(tmp_path / "Applications")[0] == s2i                  # the Applications folder itself
    r = si.install_copy(s2i, tmp_path / "w" / "tools" / "Sym2Int")
    tool = Path(r["dir"])
    assert (tool / "Sym2Int" / "Sym2Int.m").is_file() and (tool / "GroupMath" / "Kernel" / "init.m").is_file()
    assert not (tool / "GroupMath" / "Documentation").exists()
    assert r["versions"] == {"Sym2Int": "2.3", "GroupMath": "1.1.2"} and si.version(tool) == "2.3 (GroupMath 1.1.2)"
    with pytest.raises(FileExistsError):
        si.install_copy(s2i, tool)
    assert si.install_copy(s2i, tool, force=True)["renamed"]
    lone = make_install(tmp_path / "lone", groupmath=False)
    with pytest.raises(FileNotFoundError, match="GroupMath"):
        si.find_parts(lone)
    with pytest.raises(FileNotFoundError):
        si.find_parts(tmp_path / "Applications" / "GroupMath")


# ----------------------------------------------------------------------------- the command
@pytest.fixture
def ws(tmp_path):
    s2i = make_install(tmp_path / "Applications")
    exe = make_wolframscript(tmp_path / "bin")
    w = tmp_path / "w"
    r = run("init", w, "--sym2int-src", s2i, "--wolframscript", exe, cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Sym2Int 2.3 and GroupMath 1.1.2 → tools/Sym2Int (copy)" in r.stdout
    for m in ("scotogenic", "m533", "sm"):
        shutil.copy(EX / f"{m}.yaml", w / "models" / f"{m}.yaml")
    return w


def test_command(ws):
    r = run("sym2int", "models/scotogenic.yaml", cwd=ws)
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    assert "Sym2Int · ScotogenicHM · operators up to dimension 4" in out
    assert "Sym2Int 2.3, GroupMath 1.1.2" in out
    assert "Operator types: 11 allowed by the symmetries (7 more break Z2 and are left out)" in out
    assert "dimension 4: 8 types, 78 real parameters" in out
    assert "✓ Sym2Int agrees with the checks up to dimension 4: the same 11 operator types" in out
    assert "Operators of dimension 5" not in out
    assert "✓ The Lagrangian has every allowed operator" in out
    dest = ws / "results" / "ScotogenicHM" / "sym2int"
    s = json.loads((dest / "summary.json").read_text(encoding="utf-8"))
    assert s["ok"] and s["versions"] == {"Sym2Int": "2.3", "GroupMath": "1.1.2"} and s["comparison"]["agrees"]
    assert (dest / "operators.md").read_text(encoding="utf-8").startswith("# Sym2Int: operators of ScotogenicHM up to dimension 4")
    assert (dest / "run_sym2int.wl").is_file() and (dest / "sym2int.log").is_file()
    led = json.loads((ws / "results" / "ScotogenicHM" / "runs.json").read_text(encoding="utf-8"))
    assert led["sym2int"]["ok"] and led["sym2int"]["versions"] == {"Sym2Int": "2.3 (GroupMath 1.1.2)"}
    # --json (for the assistant) and its summary
    r = run("sym2int", "models/scotogenic.yaml", "--max-dim", "5", "--json", cwd=ws)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["step"] == "sym2int" and d["summary"]["max_dim"] == 5 and d["summary"]["comparison"]["n_types"] == 11
    assert "Operators of dimension 5 to 5" in r.stderr and "L L H H" in r.stderr
    from hepmate.agent.summaries import summarize
    sm = summarize("sym2int", d)
    assert sm["verdict"].startswith("Sym2Int agrees with the checks: the same 11 operator types up to dimension 4")
    assert sm["allowed_but_not_in_the_lagrangian"] == []
    assert sm["operators_above_dimension_4"].startswith("6 operator types of dimension 5 to 5")
    assert sm["global_symmetries"].startswith("Z2 applied by HEPmate")


def test_list_of_higher_operators(ws):
    """--max-dim 6 on the SM: the operators of dimension 5 and 6 are listed; the check stays at dimension 4."""
    r = run("sym2int", "models/sm.yaml", "--max-dim", "6", cwd=ws)
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    assert "✓ Sym2Int agrees with the checks up to dimension 4: the same 5 operator types" in out
    assert "Operators of dimension 5 to 6" in out and "    dimension 5:" in out and "    dimension 6:" in out
    assert "dimension 6: 26 types, 2806 real parameters, and 21 with derivatives or field strengths (239 real" in out
    assert "... and 7 more (operators.md)" in out                          # 47 types at dimension 6
    md = next((ws / "results").glob("*/sym2int/operators.md")).read_text(encoding="utf-8")
    assert "## Dimension 6" in md and "(up to dimension 4)" in md


def test_missing_terms_in_the_output(ws):
    r = run("sym2int", "models/m533.yaml", cwd=ws)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "⚠ Allowed operators that the Lagrangian does not have, or has with fewer terms" in r.stdout
    assert "DeltaS* DeltaS* DeltaS DeltaS: 1 terms for 2 independent contractions" in r.stdout


def test_doctor_and_status(ws):
    r = run("doctor", "--json", cwd=ws)
    rows = _rows(r.stdout)
    assert rows["Sym2Int"]["status"] == "ok" and rows["Sym2Int"]["version"] == "2.3 (GroupMath 1.1.2)"
    assert run("sym2int", "models/scotogenic.yaml", cwd=ws).returncode == 0
    st = json.loads(run("status", "models/scotogenic.yaml", "--json", cwd=ws).stdout)
    row = next(x for x in st["rows"] if x["key"] == "sym2int")
    assert row["state"] == "ok" and row["stage"] == "Sym2Int" and row["point"] is None
    y = ws / "models" / "scotogenic.yaml"
    text = y.read_text(encoding="utf-8")
    assert "  - {name: Z2, kind: Z, n: 2}" in text
    y.write_text(text.replace("  - {name: Z2, kind: Z, n: 2}", "  - {name: Z2, kind: Z, n: 2}\n  - {name: Z2b, kind: Z, n: 2}"),
                 encoding="utf-8")
    st = json.loads(run("status", "models/scotogenic.yaml", "--json", cwd=ws).stdout)
    row = next(x for x in st["rows"] if x["key"] == "sym2int")
    assert row["state"] == "outdated" and row["command"] == "hepmate sym2int models/scotogenic.yaml"


def test_without_sym2int(tmp_path):
    w = tmp_path / "w"
    assert run("init", w, cwd=tmp_path).returncode == 0
    shutil.copy(EX / "scotogenic.yaml", w / "models" / "s.yaml")
    r = run("sym2int", "models/s.yaml", cwd=w)
    assert r.returncode == 2 and "--sym2int-src" in r.stderr
    rows = _rows(run("doctor", "--json", cwd=w).stdout)
    assert rows["Sym2Int"]["status"] == "unconfigured" and rows["Sym2Int"]["fix"].endswith("get sym2int")
    st = json.loads(run("status", "models/s.yaml", "--json", cwd=w).stdout)
    assert next(x for x in st["rows"] if x["key"] == "sym2int")["state"] == "unavailable"


@pytest.mark.parametrize("mode,expect", [("noload", "✗"), ("notalist", "instead of a list"),
                                         ("garbled", "could not be read")])
def test_failures(ws, tmp_path, mode, expect):
    exe = make_wolframscript(tmp_path / f"bin_{mode}", mode)
    r = run("sym2int", "models/scotogenic.yaml", "--wolframscript", exe, cwd=ws)
    assert r.returncode == 1, r.stdout + r.stderr
    assert expect in r.stdout + r.stderr
    s = json.loads((ws / "results" / "ScotogenicHM" / "sym2int" / "summary.json").read_text(encoding="utf-8"))
    assert s["ok"] is False
    led = json.loads((ws / "results" / "ScotogenicHM" / "runs.json").read_text(encoding="utf-8"))
    assert led["sym2int"]["ok"] is False


def test_timeout(ws, tmp_path):
    exe = make_wolframscript(tmp_path / "bin_hang", "hang")
    r = run("sym2int", "models/scotogenic.yaml", "--wolframscript", exe, "--timeout", "2", cwd=ws)
    assert r.returncode == 1 and "No answer in 2" in r.stdout
