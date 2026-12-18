"""hepmate scan: parameters, sampling, bookkeeping/resume and the evaluator with a fake SPheno."""
import json
import stat
import sys
from pathlib import Path

import pytest

from hepmate import load_model
from hepmate import scan as sc
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


# ------------------------------------------------------------------ parameters
def test_parse_param():
    p = sc.parse_param("MINPAR.5=1e-11:1e-9:log")
    assert (p.name, p.lo, p.hi, p.log) == ("MINPAR.5", 1e-11, 1e-9, True)
    assert sc.parse_param("mnin.1.1=200:1000").name == "MNIN.1.1"
    for bad in ("MINPAR.5", "MINPAR.5=1:2:3:4", "MINPAR.5=a:b", "MINPAR.5=2:1", "MINPAR.5=-1:1:log",
                "MINPAR 5=1:2", "MINPAR.5=1:2:cube"):
        with pytest.raises(ValueError):
            sc.parse_param(bad)


def test_params_from_yaml():
    ps = sc.params_from_yaml({"MINPAR.5": {"min": 1e-11, "max": 1e-9, "scale": "log"}, "MNIN.1.1": [200, 1000]})
    assert [(p.name, p.log) for p in ps] == [("MINPAR.5", True), ("MNIN.1.1", False)]
    with pytest.raises(ValueError):
        sc.params_from_yaml({"MINPAR.5": 3})


def test_unit_roundtrip():
    for p in (sc.Param("MINPAR.1", 2, 10), sc.Param("MINPAR.5", 1e-11, 1e-9, True)):
        for u in (0.0, 0.3, 1.0):
            assert p.unit(p.value(u)) == pytest.approx(u)


# ------------------------------------------------------------------ sampling
PARAMS = [sc.Param("MINPAR.1", 0.0, 1.0), sc.Param("MINPAR.5", 1e-11, 1e-9, True)]


def test_random_is_reproducible_and_in_range():
    a = sc.sample(PARAMS, 50, "random", seed=7)
    assert a == sc.sample(PARAMS, 50, "random", seed=7) and a != sc.sample(PARAMS, 50, "random", seed=8)
    assert all(0 <= x["MINPAR.1"] <= 1 and 1e-11 <= x["MINPAR.5"] <= 1e-9 for x in a)


def test_random_prefix_is_stable():
    """A longer scan with the same seed starts with the points of a shorter one."""
    assert sc.sample(PARAMS, 20, "random", 3)[:10] == sc.sample(PARAMS, 10, "random", 3)


def test_lhs_has_one_point_per_stratum():
    n = 40
    pts = sc.sample(PARAMS, n, "lhs", seed=1)
    for p in PARAMS:
        strata = sorted(int(p.unit(x[p.name]) * n) for x in pts)
        assert strata == list(range(n))


def test_grid_size_and_corners():
    pts = sc.sample(PARAMS, 25, "grid")
    assert len(pts) == 25
    assert {x["MINPAR.1"] for x in pts} == {0.0, 0.25, 0.5, 0.75, 1.0}
    assert min(x["MINPAR.5"] for x in pts) == pytest.approx(1e-11) and max(x["MINPAR.5"] for x in pts) == pytest.approx(1e-9)


def test_sample_errors():
    with pytest.raises(ValueError):
        sc.sample([], 5)
    with pytest.raises(ValueError):
        sc.sample(PARAMS, 5, "halton")


# ------------------------------------------------------------------ run_scan
def fake_eval(values, i):
    if i == 3:
        return "spheno_failed", {}, {}
    return "ok", {"m(etR)": 100 * values["MINPAR.1"], "BR(mu->egamma)": 1e-13 * (i + 1)}, {}


def test_run_scan_writes_rows_and_csv(tmp_path):
    pts = sc.sample(PARAMS, 6, "random", 1)
    s = sc.run_scan(tmp_path / "s", {"model": "M"}, PARAMS, pts, fake_eval)
    assert (s["points"], s["done"], s["ok"], s["failed"]) == (6, 6, 5, 1)
    lines = (tmp_path / "s" / "points.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "index,MINPAR.1,MINPAR.5,status,seconds,BR(mu->egamma),m(etR)"
    assert len(lines) == 7 and lines[4].split(",")[3] == "spheno_failed"


def test_resume_does_not_repeat_points(tmp_path):
    pts = sc.sample(PARAMS, 6, "random", 1)
    calls = []
    clock = iter(range(0, 1000, 10))

    def ev(values, i):
        calls.append(i)
        return fake_eval(values, i)
    first = sc.run_scan(tmp_path / "s", {"model": "M"}, PARAMS, pts, ev, max_time=25, now=lambda: next(clock))
    assert first["stopped"] == "max_time" and first["done"] < 6
    sc.run_scan(tmp_path / "s", {"model": "M"}, PARAMS, pts, ev, resume=True)
    assert sorted(calls) == list(range(6))                     # each point exactly once
    assert len((tmp_path / "s" / "points.csv").read_text(encoding="utf-8").splitlines()) == 7


def test_existing_folder_and_other_configuration(tmp_path):
    pts = sc.sample(PARAMS, 3, "random", 1)
    sc.run_scan(tmp_path / "s", {"model": "M"}, PARAMS, pts, fake_eval)
    with pytest.raises(FileExistsError):
        sc.run_scan(tmp_path / "s", {"model": "M"}, PARAMS, pts, fake_eval)
    with pytest.raises(ValueError, match="otra configuración"):
        sc.run_scan(tmp_path / "s", {"model": "M", "seed": 2}, PARAMS, sc.sample(PARAMS, 3, "random", 2), fake_eval, resume=True)


def test_a_crash_is_recorded_not_fatal(tmp_path):
    def ev(values, i):
        if i == 1:
            raise RuntimeError("boom")
        return "ok", {"x": 1.0}, {}
    s = sc.run_scan(tmp_path / "s", {"model": "M"}, PARAMS, sc.sample(PARAMS, 3, "random", 1), ev)
    assert s["ok"] == 2
    rows = sc.read_rows(tmp_path / "s" / "points.jsonl")
    assert rows[1]["status"].startswith("error: RuntimeError: boom")


def test_read_rows_ignores_a_cut_line(tmp_path):
    f = tmp_path / "p.jsonl"
    f.write_text('{"index": 0, "params": {}, "status": "ok"}\n{"index": 1, "par', encoding="utf-8")
    assert [r["index"] for r in sc.read_rows(f)] == [0]


# ------------------------------------------------------------------ Evaluator with a fake SPheno
FAKE_BIN = """#!/bin/sh
# awk prints decimals with the locale's separator (207,5 under es_ES): force the C locale
export LC_ALL=C
v=$(awk '/^Block MINPAR/{f=1;next} /^Block/{f=0} f&&$1==1{print $2}' "$1")
case "$v" in 9*) exit 3;; esac
printf 'Block MASS\\n 25 1.25E+02 # hh_1\\n 1001 %s # etR\\n 1012 -3.45E+02 # N_1\\n' "$(awk "BEGIN{print $v*1000}")" > "$2"
printf 'Block FlavorKitLFV\\n 701 %s # BR(mu->e gamma)\\n' "$(awk "BEGIN{print $v*1e-13}")" >> "$2"
"""
TEMPLATE = "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\nBlock SPhenoInput\n 50 1 # phases\n"


@pytest.fixture
def ws(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE_BIN, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    return Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")


@pytest.mark.posix_shell
def test_evaluator_runs_spheno_and_reads_observables(ws, tmp_path):
    model = load_model(str(SCOTO))
    ev = sc.Evaluator(str(SCOTO), model, ws, ("spheno",), [], tmp_path / "w")
    status, obs, info = ev({"MINPAR.1": 0.5}, 0)
    assert status == "ok"
    assert obs["m(etR)"] == pytest.approx(500.0) and obs["m(N_1)"] == pytest.approx(345.0)   # |mass|
    assert obs["BR(mu->egamma)"] == pytest.approx(0.5e-13)
    sent = (tmp_path / "w" / "LesHouches.in.ScotogenicHM").read_text(encoding="utf-8")
    assert "MODSEL" in sent and sent.count("MINPAR") >= 1


@pytest.mark.posix_shell
def test_evaluator_failed_point_keeps_input_and_log(ws, tmp_path):
    model = load_model(str(SCOTO))
    ev = sc.Evaluator(str(SCOTO), model, ws, ("spheno",), [], tmp_path / "w")
    status, obs, _ = ev({"MINPAR.1": 9.0}, 4)
    assert status == "spheno_failed" and obs == {}
    assert (tmp_path / "w" / "failed" / "4" / "LesHouches.in.ScotogenicHM").exists()


@pytest.mark.posix_shell
def test_evaluator_needs_the_binary_and_valid_stages(ws, tmp_path):
    model = load_model(str(SCOTO))
    with pytest.raises(ValueError):
        sc.Evaluator(str(SCOTO), model, ws, ("micromegas",), [], tmp_path / "w")
    (ws.spheno / "bin" / "SPhenoScotogenicHM").unlink()
    with pytest.raises(FileNotFoundError):
        sc.Evaluator(str(SCOTO), model, ws, ("spheno",), [], tmp_path / "w")


@pytest.mark.posix_shell
def test_scan_command_end_to_end(ws, tmp_path, monkeypatch, capsys):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    rc = hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.9", "--points", "4", "--label", "t1", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["ok"] == 4 and out["label"] == "t1"
    csv = (ws.root / "results" / "ScotogenicHM" / "scan" / "t1" / "points.csv").read_text(encoding="utf-8").splitlines()
    assert csv[0].startswith("index,MINPAR.1,status") and len(csv) == 5
    rc = hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.9", "--points", "4", "--label", "t1"])
    assert rc == 3                                                       # never overwrites a scan


# ------------------------------------------------------------------ fit
from hepmate import fit as ft  # noqa: E402
from hepmate import plot as pl  # noqa: E402


def test_parse_data():
    d = ft.parse_data([{"observable": "a", "value": 1, "sigma": 0.1}, {"observable": "b", "upper": 1e-13},
                       {"observable": "c", "lower": 5.0, "log": False, "width": 2}])
    assert [(x.kind, x.log, x.scale) for x in d] == [("gauss", False, 0.1), ("upper", True, 0.1), ("lower", False, 2.0)]
    for bad in (None, [], [{"value": 1}], [{"observable": "a", "value": 1}], [{"observable": "a"}],
                [{"observable": "a", "value": -1, "sigma": 1, "log": True}]):
        with pytest.raises(ValueError):
            ft.parse_data(bad)


def test_chi2_terms():
    d = ft.parse_data([{"observable": "a", "value": 1.0, "sigma": 0.1},
                       {"observable": "b", "upper": 1e-13, "width": 0.5},
                       {"observable": "c", "value": 100, "sigma": 0.3, "log": True}])
    ts = ft.terms(d, {"a": 1.2, "b": 1e-14, "c": 100.0})
    assert ts[0]["pull"] == pytest.approx(2.0) and ts[1]["chi2"] == 0 and ts[2]["chi2"] == pytest.approx(0)
    assert ft.chi2(d, {"a": 1.0, "b": 1e-12, "c": 100.0}) == pytest.approx((1 / 0.5) ** 2)   # one decade over
    assert ft.chi2(d, {"a": 1.0, "b": 1e-14, "c": 0.0}) >= 1e6
    with pytest.raises(KeyError):
        ft.terms(d, {"a": 1.0})
    assert ft.n_data(d, ft.terms(d, {"a": 1, "b": 1e-14, "c": 100})) == 2     # inactive limit not counted


def quad_eval(values, i):
    x = values["MINPAR.1"]
    return "ok", {"y": x ** 2, "BR(mu->egamma)": 1e-13}, {}


FIT_PARAMS = [sc.Param("MINPAR.1", 0.0, 4.0)]
FIT_DATA = ft.parse_data([{"observable": "y", "value": 2.25, "sigma": 0.05}])


@pytest.mark.parametrize("method", ["de", "nelder-mead"])
def test_fit_finds_the_minimum(tmp_path, method):
    r = ft.run_fit(tmp_path / "f", {"model": "M"}, FIT_PARAMS, FIT_DATA, quad_eval, method, max_evals=200, seed=3)
    assert r["best"]["params"]["MINPAR.1"] == pytest.approx(1.5, abs=0.05)
    assert r["best"]["chi2"] < 1 and r["evaluations"] <= 200
    assert (tmp_path / "f" / "best.json").exists() and (tmp_path / "f" / "history.csv").exists()
    assert "chi2" in (tmp_path / "f" / "history.csv").read_text(encoding="utf-8").splitlines()[0]


def test_fit_is_reproducible_and_respects_max_evals(tmp_path):
    a = ft.run_fit(tmp_path / "a", {}, FIT_PARAMS, FIT_DATA, quad_eval, "de", max_evals=30, seed=5)
    b = ft.run_fit(tmp_path / "b", {}, FIT_PARAMS, FIT_DATA, quad_eval, "de", max_evals=30, seed=5)
    assert a["evaluations"] == 30 and a["stopped"] == "max_evals"
    assert a["best"]["params"] == b["best"]["params"]


def test_fit_failures_and_missing_observable(tmp_path):
    r = ft.run_fit(tmp_path / "a", {}, FIT_PARAMS, FIT_DATA, lambda v, i: ("spheno_failed", {}, {}), max_evals=10)
    assert r["best"] is None
    with pytest.raises(ValueError, match="no produce"):
        ft.run_fit(tmp_path / "b", {}, FIT_PARAMS, ft.parse_data([{"observable": "zz", "value": 1, "sigma": 1}]),
                   quad_eval, max_evals=10)
    with pytest.raises(FileExistsError):
        ft.run_fit(tmp_path / "a", {}, FIT_PARAMS, FIT_DATA, quad_eval)


def test_fit_dof_and_pvalue(tmp_path):
    data = ft.parse_data([{"observable": "y", "value": 2.25, "sigma": 0.05},
                          {"observable": "BR(mu->egamma)", "value": 1e-13, "sigma": 1e-14}])
    r = ft.run_fit(tmp_path / "f", {}, FIT_PARAMS, data, quad_eval, max_evals=60, seed=1)
    assert r["dof"] == 1 and 0 <= r["p_value"] <= 1


def test_fit_x0_start(tmp_path):
    r = ft.run_fit(tmp_path / "f", {}, FIT_PARAMS, FIT_DATA, quad_eval, "nelder-mead", max_evals=40, x0={"MINPAR.1": 1.4})
    assert r["best"]["params"]["MINPAR.1"] == pytest.approx(1.5, abs=0.02)


# ------------------------------------------------------------------ plot
def test_where_and_select():
    rows = [{"status": "ok", "a": 1.0}, {"status": "ok", "a": 5.0}, {"status": "spheno_failed", "a": 0.0}, {"status": "ok"}]
    assert [r["a"] for r in pl.select(rows, pl.parse_where(["a<=5", "a > 0.5"]))] == [1.0, 5.0]
    assert len(pl.select(rows, ok_only=False)) == 4
    for bad in ("a", "a<<3", "a<x"):
        with pytest.raises(ValueError):
            pl.parse_where([bad])


def test_is_allowed():
    d = ft.parse_data([{"observable": "a", "value": 1.0, "sigma": 0.1}, {"observable": "b", "upper": 1e-13}])
    assert pl.is_allowed({"a": 1.1, "b": 1e-14}, d)
    assert not pl.is_allowed({"a": 1.5, "b": 1e-14}, d)
    assert not pl.is_allowed({"a": 1.0, "b": 1e-12}, d)
    assert not pl.is_allowed({"a": 1.0}, d)


def test_plot_writes_png(tmp_path):
    pytest.importorskip("matplotlib")
    rows = [{"MINPAR.1": 0.1 * i, "y": 10.0 ** (i % 5), "c": float(i), "status": "ok"} for i in range(1, 30)]
    d = ft.parse_data([{"observable": "y", "upper": 100.0}])
    out = pl.make_plot(rows, tmp_path / "p" / "a.png", "MINPAR.1", "y", "c", logy=True, limits=d)
    assert out.read_bytes()[:4] == b"\x89PNG"
    assert pl.make_plot(rows, tmp_path / "h.png", hist="y", logx=True).exists()
    with pytest.raises(ValueError, match="no encontrada"):
        pl.make_plot(rows, tmp_path / "x.png", "nope", "y")
    with pytest.raises(ValueError, match="No hay puntos"):
        pl.make_plot([], tmp_path / "x.png", "MINPAR.1", "y")


@pytest.mark.posix_shell
def test_fit_and_plot_commands_end_to_end(ws, tmp_path, monkeypatch, capsys):
    pytest.importorskip("matplotlib")
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + "\nfit:\n  params: {MINPAR.1: [0.1, 0.9]}\n  data:\n"
                    "    - {observable: m(etR), value: 500, sigma: 5}\n    - {observable: BR(mu->egamma), upper: 1.0e-13}\n", encoding="utf-8")
    assert hm.main(["scan", str(spec), "--points", "8", "--label", "s1", "--method", "grid"]) == 0
    rc = hm.main(["fit", str(spec), "--label", "f1", "--max-evals", "40", "--from-scan", "s1", "--json"])
    cap = capsys.readouterr().out
    res = json.loads(cap[cap.index('{\n "method"'):]) if '{\n "method"' in cap else json.loads(cap[cap.rindex("\n{") :])
    assert rc == 0 and res["best"]["params"]["MINPAR.1"] == pytest.approx(0.5, abs=0.03)
    assert hm.main(["plot", str(spec), "f1", "--x", "MINPAR.1", "--y", "chi2", "--logy", "--limits", "--json"]) == 0
    assert hm.main(["plot", str(spec), "s1", "--x", "MINPAR.1", "--y", "m(etR)", "--allowed", "--nsigma", "50"]) == 0
    assert (ws.root / "results" / "ScotogenicHM" / "scan" / "s1" / "plots" / "m_etR_vs_MINPAR.1.png").exists()
    assert hm.main(["plot", str(spec), "nonexistent", "--x", "a", "--y", "b"]) == 2
    assert hm.main(["plot", str(spec), "s1", "--x", "MINPAR.1", "--y", "m(etR)", "--out", "/tmp/outside.png"]) == 2


# ------------------------------------------------------------------ LaTeX labels
def test_label_for():
    assert pl.label_for("omega_h2") == r"$\Omega h^2$"
    assert pl.label_for("m(etR)") == r"$m_{\mathrm{etR}}\ [\mathrm{GeV}]$"
    assert pl.label_for("m(Chi_1)") == r"$m_{\mathrm{Chi}_{1}}\ [\mathrm{GeV}]$"
    assert pl.label_for("MNIN.1.1") == "MNIN.1.1"                              # unknown: unchanged
    assert pl.label_for("MNIN.1.1", {"MNIN.1.1": r"M_N"}) == "$M_N$"
    assert pl.label_for("m(etR)", {"m(etR)": r"$m_{\eta_R}$"}) == r"$m_{\eta_R}$"      # no double $


@pytest.mark.posix_shell
def test_plot_with_labels_and_command(ws, tmp_path, monkeypatch, capsys):
    pytest.importorskip("matplotlib")
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + "\nlabels:\n  MINPAR.1: 'M_N\\ [\\mathrm{GeV}]'\n  m(etR): 'm_{\\eta_R}'\n", encoding="utf-8")
    assert hm.main(["scan", str(spec), "--param", "MINPAR.1=0.1:0.9", "--points", "5", "--label", "s1"]) == 0
    assert hm.main(["plot", str(spec), "s1", "--x", "MINPAR.1", "--y", "m(etR)", "--ylabel", r"m\ [\mathrm{GeV}]"]) == 0
    assert hm.main(["plot", str(spec), "s1", "--hist", "m(etR)"]) == 0
    out = tmp_path.joinpath("x.png")
    assert pl.make_plot([{"a": 1.0, "b": 2.0, "status": "ok"}], out, "a", "b", labels={"a": r"\alpha", "b": r"\beta^2"}).exists()
