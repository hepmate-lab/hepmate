"""``hepmate calc`` (simple arithmetic evaluated by the code) and the ``exchange/`` folder of a work folder."""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from hepmate.calc import CalcError, Calculator, split_statements
from hepmate.agent.files import FREE, READ_ONLY, WorkFolder
from hepmate.agent.tools import COMMANDS, Context, Toolbox
from hepmate.workspace import EXCHANGE, create_workspace, exchange_dir

REPO = Path(__file__).resolve().parents[1]

SPECTRUM = """\
Block MASS  # Mass spectrum
        25     1.25090000E+02  # hh
   1000012     5.00000000E+02  # Nv
Block NMIX Q=  1.0E+03
  1  1     9.9E-01   # N(1,1)
Block HiggsCouplingsFermions #
    9.92479000E-01    0.00000000E+00   3    25    13   -13 # h mu mu
Block HiggsCouplingsBosons #
    1.00000000E+00   3    25    24   -24 # h W W
DECAY        25     4.07000000E-03   # hh
     5.80000000E-01    2           -5            5   # BR(hh -> Fd_3^* Fd_3 )
     2.20000000E-04    2          -13           13   # BR(hh -> Fe_2^* Fe_2 )
"""


@pytest.fixture(autouse=True)
def english():
    from hepmate import i18n
    i18n.set_language("en")


@pytest.fixture
def work(tmp_path):
    w = tmp_path / "work"
    create_workspace(w)
    (w / "results/Scoto/spheno").mkdir(parents=True)
    (w / "results/Scoto/spheno/summary.json").write_text(
        json.dumps({"point": "base", "observables": {"BR_mu_e_gamma": 1.5e-13}, "masses": [91.19, 125.09],
                    "ok": True}), encoding="utf-8")
    (w / "results/Scoto/spheno/SPheno.spc").write_text(SPECTRUM, encoding="utf-8")
    (tmp_path / "secret.json").write_text('{"x": 1}', encoding="utf-8")
    return w


def run(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "hepmate", *args], capture_output=True, text=True,
                          encoding="utf-8", cwd=cwd or REPO, env={**__import__("os").environ, "PYTHONPATH": str(REPO),
                                                                   "HEPMATE_LANG": "en"})


# ------------------------------------------------------------------ calc: the evaluator
def test_arithmetic_variables_and_functions():
    c = Calculator()
    rows = c.run(["a = 3.2e-3; b = a**2/(16*pi**2)", "sqrt(2)*174.1", "log(100, 10)", "2**10", "7 // 2; 7 % 2"])
    assert [r["name"] for r in rows] == ["a", "b", None, None, None, None, None]
    assert rows[1]["value"] == pytest.approx(3.2e-3 ** 2 / (16 * math.pi ** 2), rel=1e-15)
    assert rows[2]["value"] == pytest.approx(math.sqrt(2) * 174.1)
    assert rows[3]["value"] == pytest.approx(2.0) and rows[4]["value"] == 1024
    assert [r["value"] for r in rows[5:]] == [3, 1]
    assert c.variables == {"a": 3.2e-3, "b": rows[1]["value"]}
    assert Calculator().run(["sqrt(-4)"])[0]["value"] == 2j                 # complex where a physicist expects it
    assert Calculator().run(["max([1, 5, 3]) - min(2, 4)"])[0]["value"] == 3
    assert Calculator().run(["abs(3 + 4j); conj(1+2j)"])[1]["value"] == 1 - 2j
    assert split_statements("a = 1;\n b = 2 ;; ") == ["a = 1", "b = 2"]


@pytest.mark.parametrize("text, message", [
    ("__import__('os').system('true')", "not allowed"),
    ("__import__('os')", "names starting with '_'"),
    ("open('x')", "unknown name 'open'"),
    ("(1).__class__", "not allowed"),
    ("sqrt.__globals__", "not allowed"),
    ("eval('1')", "unknown name 'eval'"),
    ("import os", "not an expression"),
    ("x = y = 1", "only 'name = expression'"),
    ("sqrt = 2", "is a function"),
    ("x + 1", "unknown name 'x'"),
    ("1/0", "division by zero"),
    ("array([1.0, 2.0]) / 0", "division by zero"),
    ("10.0**400", "overflow"),
    ("(2**9999)**9999", "integer power too large"),
    ("9**10**9", "integer power too large"),
    ("factorial(100000)", "between 0 and 1000"),
    ("'a' * 3", "only works on numbers"),
    ("[1, 2] * 3", "only works on numbers"),
    ("sqrt + 1", "a function given"),
    ("range(10**9)", "at most"),
    ("zeros(10**4, 10**4)", "at most"),
    ("1 +", "syntax error"),
    ("lambda *a: 1", "only plain arguments"),
    ("(lambda x: x)(1, 2)", "takes 1 argument"),
    ("integrate(lambda x: x, [0])", "every interval"),
    ("findroot(lambda x: x**2 + 1, 0, 1)", "same sign"),
    ("B0(1, 0, 0, 0)", "mu2 must be positive"),
    ("B0(0, 0, 0, 1)", "scaleless"),
    ("C0(0, 0, 10, 1, 1, 1)", "denominator vanishes"),
    ("inv([[1, 2], [2, 4]])", "inv()"),
    ("eigh([1, 2, 3])", "square matrix"),
    ("[1, 2][5]", "out of range"),
])
def test_refused(text, message):
    with pytest.raises(CalcError, match=message.replace("(", r"\(").replace(")", r"\)").replace("*", r"\*")):
        Calculator().run([text])


def test_language_subset():
    c = Calculator()
    rows = c.run(["f = lambda x, y: x*y", "f(2, 3)", "[k**2 for k in range(4) if k != 2]",
                  "sum(f(i, j) for i in range(3) for j in range(2))", "1 if 2 > 1 else 0", "1 < 2 < 3 and not 0",
                  "a, b = (1, 2)", "m = array([[1, 2], [3, 4]]); m[1, 0]; m[:, 1]; m @ m", "len([1, 2, 3])"])
    v = [r["value"] for r in rows]
    assert v[1] == 6 and v[2] == [0, 1, 9] and v[3] == 3 and v[4] == 1 and v[5] is True
    assert c.variables["a"] == 1 and c.variables["b"] == 2
    assert v[8] == 3 and v[9].tolist() == [2, 4] and v[10].tolist() == [[7, 10], [15, 22]] and v[11] == 3


def test_integrals_roots_and_loop_functions():
    c = Calculator()
    v = [r["value"] for r in c.run([
        "integrate(lambda x: x*log(x), [0, 1])",                                  # endpoint singularity
        "integrate(lambda x: exp(-x**2), [-inf, inf])",
        "integrate(lambda x, y: x*y, [0, 1], [0, lambda x: 1 - x])",              # Feynman simplex
        "integrate(lambda x: log(x - 0.5 + 0j), [0, 1], points=[0.5])",           # complex integrand
        "findroot(lambda x: x**3 - 2, 0, 2)", "findroot(lambda x: cos(x) - x, 1)",
        "li2(1)", "li2(-1)", "polylog(3, 1)", "gamma(5)", "besselk(2, 1.5)",
        "A0(4, 4)", "A0(0, 1)", "B0(0, 1, 1, 1)", "B0(0, 2, 2, 1)", "B0(10, 1, 1, 1)", "B0(5, 0, 0, 1)",
        "B0(1e4, 100, 400, 1e4)", "C0(0, 0, 0, 1, 1, 1)", "C0(0, 0, 0, 2, 3, 5)",
        "-integrate(lambda x, y: 1/(2*x + 3*y + 5*(1 - x - y)), [0, 1], [0, lambda x: 1 - x])",
    ])]
    assert v[0] == pytest.approx(-0.25, abs=1e-12) and v[1] == pytest.approx(math.sqrt(math.pi), rel=1e-12)
    assert v[2] == pytest.approx(1 / 24, rel=1e-12)
    exact = complex(-math.log(2) - 1, math.pi / 2)              # ∫0^1 ln(x - 1/2 + i0) dx
    assert v[3] == pytest.approx(exact, abs=1e-9)
    assert v[4] == pytest.approx(2 ** (1 / 3), rel=1e-14) and v[5] == pytest.approx(0.7390851332151607)
    assert v[6] == pytest.approx(math.pi ** 2 / 6) and v[7] == pytest.approx(-math.pi ** 2 / 12)
    assert v[8] == pytest.approx(1.2020569031595942) and v[9] == pytest.approx(24)
    assert v[10] == pytest.approx(0.5836559632566508, rel=1e-12)
    assert v[11] == 4.0 and v[12] == 0.0 and v[13] == pytest.approx(0, abs=1e-14)
    assert v[14] == pytest.approx(-math.log(2), rel=1e-12)
    beta = math.sqrt(1 - 4 / 10)                                 # B0(p², m², m²) above threshold, μ = m
    assert v[15] == pytest.approx(complex(2 + beta * math.log((1 - beta) / (1 + beta)), math.pi * beta), rel=1e-10)
    assert v[16] == pytest.approx(complex(2 - math.log(5), math.pi), rel=1e-10)
    lam = 1e8 + 100 ** 2 + 400 ** 2 - 2 * (1e4 * 100 + 1e4 * 400 + 100 * 400)
    assert v[17].imag == pytest.approx(math.pi * math.sqrt(lam) / 1e4, rel=1e-10)
    assert v[18] == pytest.approx(-0.5, rel=1e-12) and v[19] == pytest.approx(v[20], rel=1e-10)


def test_linear_algebra():
    c = Calculator()
    v = [r["value"] for r in c.run([
        "M = array([[1, 0.1], [0.1, 2]])", "vals, U = eigh(M)", "dagger(U) @ M @ U",
        "m, V = takagi([[0, 1j], [1j, 0.5]])", "transpose(V) @ array([[0, 1j], [1j, 0.5]]) @ V",
        "det(inv(M)) * det(M)", "sqrtm(diag([4, 9]))", "trace(expm(zeros(2, 2)))"])]
    assert np.allclose(v[2], np.diag(c.variables["vals"]))
    assert np.allclose(v[4], np.diag(c.variables["m"])) and min(c.variables["m"]) >= 0
    assert v[5] == pytest.approx(1) and np.allclose(v[6], np.diag([2, 3])) and v[7] == pytest.approx(2)


def test_timeout():
    c = Calculator(timeout=1)
    with pytest.raises(CalcError, match="stopped after 1 s"):
        c.run(["sum(k*k for k in range(10**7))"])


def test_reads_numbers_from_result_files(work):
    c = Calculator(work, cwd=work / "results")                     # relative paths: current folder, then work folder
    rows = c.run(['br = json_value("results/Scoto/spheno/summary.json", "observables.BR_mu_e_gamma")',
                  'br / 4.2e-13',
                  'json_value("Scoto/spheno/summary.json", "masses.-1")',
                  'slha_value("results/Scoto/spheno/SPheno.spc", "MASS", 25)',
                  'slha_value("results/Scoto/spheno/SPheno.spc", "nmix", 1, 1)',
                  'slha_width("results/Scoto/spheno/SPheno.spc", 25) * 1e3',
                  'slha_br("results/Scoto/spheno/SPheno.spc", 25, 13, -13)',
                  'slha_value("results/Scoto/spheno/SPheno.spc", "HiggsCouplingsFermions", 25, 13, -13)',
                  'slha_value("results/Scoto/spheno/SPheno.spc", "HiggsCouplingsBosons", 25, 24, -24)'])
    assert [r["value"] for r in rows] == [1.5e-13, pytest.approx(1.5 / 4.2), 125.09, 125.09, 0.99,
                                          pytest.approx(4.07), 2.2e-4,                  # daughters in any order
                                          0.992479, 1.0]       # value first, then the PDG codes (17 Dec 2026)
    assert c.files == ["results/Scoto/spheno/summary.json", "results/Scoto/spheno/SPheno.spc"]
    for text, message in [('json_value("results/Scoto/spheno/summary.json", "observables.nope")', "no entry 'nope'"),
                          ('json_value("results/Scoto/spheno/summary.json", "point")', "not a number"),
                          ('json_value("results/Scoto/spheno/summary.json", "ok")', "not a number"),
                          ('json_value("results/Scoto/missing.json", "x")', "does not exist"),
                          (f'json_value("{(work.parent / "secret.json").as_posix()}", "x")', "outside the work folder"),
                          ('json_value("../secret.json", "x")', "outside the work folder"),
                          ('slha_value("results/Scoto/spheno/SPheno.spc", "MASS", 37)', "no number at MASS 37"),
                          ('slha_width("results/Scoto/spheno/SPheno.spc", 35)', "no DECAY block for 35"),
                          ('slha_br("results/Scoto/spheno/SPheno.spc", 25, 13, 13)', r"no channel 25 -> 13 13 .*-13 13"),
                          ('slha_br("results/Scoto/spheno/SPheno.spc", 25)', "daughters")]:
        with pytest.raises(CalcError, match=message):
            Calculator(work, cwd=work).run([text])


# ------------------------------------------------------------------ calc: the command line
def test_cli_json_and_text(work):
    p = run("calc", "v = 246.22", "v/sqrt(2)", "sqrt(-1)", "--json", cwd=work)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["returncode"] == 0 and out["value"] == {"re": 0.0, "im": 1.0}             # the last statement
    assert out["results"][1]["value"] == pytest.approx(246.22 / math.sqrt(2))
    assert [r["input"] for r in out["results"]] == ["v = 246.22", "v/sqrt(2)", "sqrt(-1)"]
    assert out["results"][2]["value"] == {"re": 0.0, "im": 1.0} and out["variables"] == {"v": 246.22}
    assert out["results"][1]["text"] == repr(246.22 / math.sqrt(2))      # full precision, not rounded
    p = run("calc", 'json_value("results/Scoto/spheno/summary.json", "masses.1") - 125', "--json", cwd=work)
    assert json.loads(p.stdout)["files_read"] == ["results/Scoto/spheno/summary.json"]
    p = run("calc", "1/0", "--json", cwd=work)
    assert p.returncode == 2 and json.loads(p.stdout) == {"returncode": 2, "error": "division by zero"}
    p = run("calc", "x = 2; x**3", cwd=work)
    assert p.returncode == 0 and "x**3" in p.stdout and p.stdout.rstrip().endswith("8")
    p = run("calc", "y", cwd=work)
    assert p.returncode == 2 and "unknown name 'y'" in p.stderr


def test_calc_is_a_command_of_the_assistant(work):
    assert "calc" in COMMANDS
    tb = Toolbox(work, default_wait=60)
    r = tb.call("hepmate", {"command": "calc", "args": ["a = 2; a*pi"], "wait": 60})
    assert r["returncode"] == 0 and r["result"]["value"] == pytest.approx(2 * math.pi)


# ------------------------------------------------------------------ exchange/
def test_new_work_folder_has_exchange(tmp_path):
    w = tmp_path / "w"
    assert create_workspace(w)
    assert (w / EXCHANGE).is_dir() and exchange_dir(w) == w / EXCHANGE
    (w / EXCHANGE).rmdir()                           # a work folder made before 8 Dec 2026
    assert not create_workspace(w)                   # init (or update) on an existing work folder adds it
    assert (w / EXCHANGE).is_dir()


def test_assistant_creates_exchange_in_an_old_work_folder(work):
    (work / EXCHANGE).rmdir()
    Toolbox(work)
    assert (work / EXCHANGE).is_dir()


def test_exchange_zone_and_writes(work):
    wf = WorkFolder(work)
    assert wf.zone("exchange/table.csv") == FREE and wf.zone("exchange/sub/notes.md") == FREE
    assert wf.zone("exchange") == READ_ONLY                         # the folder itself, as models/
    tb = Toolbox(work)
    r = tb.call("write_file", {"path": "exchange/points.csv", "content": "m,y\n1,2\n"})
    assert r["created"] and (work / "exchange/points.csv").read_text(encoding="utf-8") == "m,y\n1,2\n"
    r = tb.call("edit_file", {"path": "exchange/points.csv", "old_string": "1,2", "new_string": "3,4"})
    assert r["backup"] and (work / r["backup"]).read_text(encoding="utf-8") == "m,y\n1,2\n"
    err = tb.call("write_file", {"path": "results/mine.csv", "content": "x\n"})["error"]
    assert "read-only" in err and "exchange/" in err


def test_copy_binary_files_only_into_exchange(work):
    fig = work / "results/Scoto/spheno/plane.png"
    fig.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00binary")
    tb = Toolbox(work)
    r = tb.call("copy_file", {"source": "results/Scoto/spheno/plane.png", "destination": "exchange/plane.png"})
    assert r["created"] and r["bytes"] == fig.stat().st_size and (work / "exchange/plane.png").read_bytes() == \
        fig.read_bytes()
    assert r["copied_from"] == "results/Scoto/spheno/plane.png"
    again = tb.call("copy_file", {"source": "results/Scoto/spheno/plane.png", "destination": "exchange/plane.png"})
    assert again["unchanged"]
    (work / "exchange/plane.png").write_bytes(b"\x00other")
    assert "overwrite=true" in tb.call("copy_file", {"source": "results/Scoto/spheno/plane.png",
                                                     "destination": "exchange/plane.png"})["error"]
    r = tb.call("copy_file", {"source": "results/Scoto/spheno/plane.png", "destination": "exchange/plane.png",
                              "overwrite": True})
    assert (work / r["backup"]).read_bytes() == b"\x00other"
    for dest in ("models/plane.png", "results/plane.png", "exchange", "../plane.png"):
        err = tb.call("copy_file", {"source": "results/Scoto/spheno/plane.png", "destination": dest})["error"]
        assert "binary" in err or "outside" in err, (dest, err)
    assert not (work / "models/plane.png").exists()


def test_prompt_and_instructions_mention_exchange_and_calc(work):
    from hepmate.agent.prompt import build
    p = build(work)
    assert "exchange/" in p and "`calc`" in p
    for name in ("CLAUDE.md", "AGENTS.md"):
        text = (REPO / name).read_text(encoding="utf-8")
        assert "`exchange/`" in text and "hepmate calc" in text and "## Calculations (`hepmate calc`)" in text
    settings = json.loads((REPO / ".claude/settings.json").read_text(encoding="utf-8"))
    assert "Edit(//**/exchange/**)" in settings["permissions"]["allow"]
