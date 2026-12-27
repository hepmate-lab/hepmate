"""Rules of the points of scan, fit and profile (hepmate.rules, 10 Dec 2026): relations, auxiliary variables,
conditions, SLHA columns and tuning; the new samplings (Sobol, grid nodes per axis, discrete values), the extension
of a finished scan, the refinement and the output file of any scan."""
import json
import math

import pytest

from hepmate import load_model
from hepmate import rules as rl
from hepmate import scan as sc
from test_scan import SCOTO, ws  # noqa: F401  (the fixture with a fake SPheno)

MODEL = load_model(str(SCOTO))


@pytest.fixture(autouse=True)
def _english(monkeypatch):
    """The messages these tests look for are the English ones."""
    from hepmate import i18n
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")


# ------------------------------------------------------------------ reading
def test_names_and_canonical_spelling():
    assert rl.names_in("2*M_N[1, 1] + sqrt(mu_eta2)/r - pi") == ["M_N[1,1]", "mu_eta2", "r"]
    assert rl.names_in("Im( y_N[1,2] ) * minpar.5") == ["Im(y_N[1,2])", "MINPAR.5"]
    assert rl.normalise("2*M_N[1, 1]") == "2*M_N[1,1]"
    assert rl.canonical("MINPAR 5") == "MINPAR 5"                     # not a name: left for the checks to refuse
    # the exponent of a number is not a name (an agent had to write 0.001 in a --tie, 15 Dec 2026)
    assert rl.names_in("3817.1 + (1e-3 - lambda5)*246.22**2/2 + 2.5E4*mu_eta2") == ["lambda5", "mu_eta2"]
    assert rl.normalise("1.e-3*M_N[1, 1] + 2E5") == "1.e-3*M_N[1,1] + 2E5"


def test_imaginary_parts_in_expressions():
    """Im(...) is read on the right of a relation too, and in the conditions and the derived columns (24 Dec 2026)."""
    from hepmate import likelihood as lk
    assert rl.parse_relations(["y_N[1,3]=2*Im(y_N[1,2])", "Im(y_N[1,3]) = -Im( y_N[1, 2] )/r"]) == [
        ("y_N[1,3]", "2*Im(y_N[1,2])"), ("Im(y_N[1,3])", "-Im(y_N[1,2])/r")]
    assert rl.parse_require("Im(y_N[1,2])**2 < 1") == ["Im(y_N[1,2])**2 < 1"]
    # y_N[1,3] = (0.5 + 2i) y_N[1,2], with y_N[1,2] itself given by relations, in any order
    rel = rl.parse_relations({"y_N[1,3]": "0.5*y_N[1,2] - 2*Im(y_N[1,2])", "Im(y_N[1,3])": "0.5*Im(y_N[1,2]) + 2*y_N[1,2]",
                              "y_N[1,2]": "a*cos(phi)", "Im(y_N[1,2])": "a*sin(phi)"})
    pr = rl.PointRules({"relations": rel, "require": rl.parse_require("Im(y_N[1,3]) > 0")}, MODEL, scanned=["a", "phi"])
    pr.check(eft=True)
    ok, vals, _ = pr.full({"a": 0.3, "phi": 0.7})
    z = (0.5 + 2j) * 0.3 * complex(math.cos(0.7), math.sin(0.7))
    assert ok and (vals["y_N[1,3]"], vals["Im(y_N[1,3])"]) == pytest.approx((z.real, z.imag))
    assert not pr.full({"a": 0.3, "phi": 0.7 + math.pi})[0]
    d = lk.read_derived({"mod": "sqrt(y_N[1,2]**2 + Im(y_N[1,2])**2)"})
    assert lk.evaluate(d["mod"], {"y_N[1,2]": 3.0, "Im(y_N[1,2])": 4.0}) == pytest.approx(5)
    for bad in ("x=Im(2*a)", "x=Im(a, b)", "x=Re(y_N[1,2])", "x=Im()"):
        with pytest.raises(ValueError):
            rl.parse_relations([bad])


def test_parse_relations_conditions_slha_tune():
    assert rl.parse_relations(["M_N[2] = 2*M_N[1]"]) == [("M_N[2]", "2*M_N[1]")]
    assert rl.parse_relations({"M_N[3]": 3000}) == [("M_N[3]", "3000")]
    for bad in (["M_N[2]"], ["M_N[2]=2*M_N[1]", "M_N[2]=3"], ["x=import os"], ["x=a.b()"]):
        with pytest.raises(ValueError):
            rl.parse_relations(bad)
    assert rl.parse_require("M_N[1] < sqrt(mu_eta2)") == ["M_N[1] < sqrt(mu_eta2)"]
    assert rl.split_condition("a-b>=c") == ("a-b", ">=", "c")
    with pytest.raises(ValueError):
        rl.parse_require(["M_N[1]"])
    assert rl.parse_slha(["SPhenoLowEnergy.21", "amu=SPhenoLowEnergy.22", "UVMIX.1.2"]) == [
        ("slha:SPHENOLOWENERGY.21", "SPHENOLOWENERGY", (21,)), ("amu", "SPHENOLOWENERGY", (22,)),
        ("slha:UVMIX.1.2", "UVMIX", (1, 2))]
    with pytest.raises(ValueError):
        rl.parse_slha(["MASS"])
    tu = rl.parse_tune("lambda1=0.05:0.5:m(hh_1)=125.1")
    assert (tu["param"], tu["lo"], tu["hi"], tu["observable"], tu["value"]) == ("lambda1", 0.05, 0.5, "m(hh_1)", 125.1)
    assert tu["tolerance"] == pytest.approx(0.01251)
    assert rl.parse_tune({"param": "lambda1", "range": [0.1, 0.3], "observable": "m(hh_1)", "value": 125,
                          "tolerance": 0.05})["tolerance"] == 0.05
    for bad in ("lambda1=0.5:0.05:m(hh_1)=125", "lambda1:m(hh_1)=125", "lambda1=0:1:omega_h2=0.12",
                "lambda1=0:1:flavio:BR(mu->egamma)=1e-13"):
        with pytest.raises(ValueError):
            rl.parse_tune(bad)
    assert rl.config({"relations": [("a", "1")], "require": [], "slha": [], "tune": None}) == {"relations": {"a": "1"}}


# ------------------------------------------------------------------ at a point
def test_relations_auxiliary_variables_and_the_point():
    spec = {"relations": rl.parse_relations(["mu_eta2=(M_N[1]/r)**2", "M_N[2]=2*M_N[1,1] + lambda5*0"]),
            "require": rl.parse_require(["M_N[1] < sqrt(mu_eta2)"])}
    r = rl.PointRules(spec, MODEL, "tev", scanned=["M_N[1]", "r"])
    assert r.auxiliary == ["r"]
    r.check()
    ok, vals, cols = r.full({"M_N[1]": 1000.0, "r": 0.5})
    assert ok and vals == {"M_N[1]": 1000.0, "mu_eta2": pytest.approx(4e6), "M_N[2]": 2000.0}   # no r
    e = rl.PointRules({"relations": rl.parse_relations(["mu_eta2=1e6 + 1.5e-3*M_N[1]**2"])}, MODEL, "tev",
                      scanned=["M_N[1]"])
    e.check()
    assert e.full({"M_N[1]": 1000.0})[1]["mu_eta2"] == pytest.approx(1e6 + 1.5e3)
    assert set(cols) == {"mu_eta2", "M_N[2]"}
    assert not r.full({"M_N[1]": 1000.0, "r": 2.0})[0]              # M_N1 above m_eta
    assert r.base_value("lambda5") == r.base_value("MINPAR.5") == 1e-9          # the point tev, by either name
    with pytest.raises(ArithmeticError):
        r.apply({"M_N[1]": 1000.0, "r": 0.0})                        # division by zero


def test_rules_checks():
    def check(rel=(), req=(), scanned=("M_N[1]",)):
        rl.PointRules({"relations": rl.parse_relations(list(rel)), "require": rl.parse_require(list(req))}, MODEL,
                      scanned=list(scanned)).check()
    check(["M_N[2]=2*M_N[1]"])
    with pytest.raises(ValueError, match="cycle"):
        check(["M_N[2]=2*M_N[3]", "M_N[3]=M_N[2]"])
    with pytest.raises(ValueError, match="scanned"):
        check(["M_N[1,1]=3"])                                        # the same entry as the scanned M_N[1]
    with pytest.raises(ValueError, match="relation"):
        check(["M_N[2]=2*M_N[1]"], scanned=("M_N[1]", "r"))          # r used by nothing
    with pytest.raises(ValueError, match="observables"):
        check(["M_N[2]=2*m(etR)"])
    with pytest.raises(ValueError, match="parameter of the model"):
        check(["foo=2"])


def test_solve():
    x, fx, n = rl.solve(lambda x: x ** 2 - 2.0, 0.0, 3.0, 1e-10)
    assert x == pytest.approx(math.sqrt(2.0)) and n < 20
    x, _, _ = rl.solve(lambda x: (x - 0.3) * (x - 2.7), 0.0, 1.0, 1e-9)          # the change of sign is inside
    assert x == pytest.approx(0.3)
    x, _, _ = rl.solve(lambda x: math.log10(x) + 3.0, 1e-6, 1.0, 1e-9, log_scale=True)
    assert x == pytest.approx(1e-3)
    with pytest.raises(rl.TuneFailed, match="no solution"):
        rl.solve(lambda x: x ** 2 + 1.0, -1.0, 1.0, 1e-6)


# ------------------------------------------------------------------ sampling
def test_discrete_values_grid_nodes_and_sobol():
    p = sc.parse_param("lambda5=1e-10,1e-9,1e-8")
    assert p.values == (1e-10, 1e-9, 1e-8) and p.as_dict()["scale"] == "values"
    assert [p.value(u) for u in (0.0, 0.34, 0.99)] == [1e-10, 1e-9, 1e-8]
    q = sc.parse_param("M_N[1]=200:1000:log:3")
    assert q.nodes == 3 and q.log
    g = sc.sample([p, q, sc.parse_param("mu_eta2=1e4:1e6")], 60, "grid")
    assert g.grid_nodes == [3, 3, 7] and len(g) == 63
    assert sorted({x["M_N[1]"] for x in g}) == pytest.approx([200, math.sqrt(2e5), 1000])
    assert sc.params_from_yaml({"a": {"values": [1, 2]}, "b": [1, 10, "log", 4]})[1].nodes == 4
    for bad in ("x=1,1", "x=1:2:log:lin", "x=1,2:3", "x=", "x=abc", "x=1,", "x=1:"):
        with pytest.raises(ValueError):
            sc.parse_param(bad)


def test_one_value_is_a_fixed_parameter():
    """NAME=v (session 1 of the paper, 16 Dec 2026: --param lambda_HS=0.3 was refused): a list of one value, the
    same at every point; with only such parameters the sampling is one point, whatever the method and n."""
    p = sc.parse_param("lambda5=0.3")
    assert p.fixed and p.values == (0.3,) and p.lo == p.hi == 0.3 and p.as_dict()["scale"] == "values"
    assert sc.parse_param("lambda5=0.1,0.3").fixed is False
    assert sc.params_from_yaml({"lambda5": {"values": [0.3]}})[0].fixed
    for m in ("random", "lhs", "sobol", "grid"):
        assert sc.sample([p, sc.parse_param("MINPAR.2=4")], 100, m, 1) == [{"lambda5": 0.3, "MINPAR.2": 4.0}]
    s = sc.sample([p], 5, "random", 1, accept=lambda x: x["lambda5"] > 1)
    assert s == [] and s.rejected == 1
    mixed = sc.sample([p, sc.parse_param("a=0:1")], 6, "grid")
    assert len(mixed) == 6 and {x["lambda5"] for x in mixed} == {0.3} and len({x["a"] for x in mixed}) == 6
    with pytest.raises(ValueError, match="different"):
        sc.parse_param("x=1,1")
    with pytest.raises(ValueError, match="scans"):
        sc.no_discrete([p], "fit")
    with pytest.raises(ValueError, match="scans"):
        sc.no_discrete([p], "fit")
    ps = [sc.parse_param("a=0:1"), sc.parse_param("b=1:100:log")]
    s5, s9 = sc.sample(ps, 5, "sobol", 4), sc.sample(ps, 9, "sobol", 4)
    assert s9[:5] == s5 and s5 != sc.sample(ps, 5, "sobol", 5)
    for k in range(2):                                                # each half of the box has its share
        assert 3 <= sum(1 for x in sc.sample(ps, 8, "sobol", 1) if (x["a"] < 0.5) == bool(k)) <= 5


def test_sampling_with_conditions():
    ps = [sc.parse_param("a=0:1"), sc.parse_param("b=0:1")]
    acc = lambda x: x["a"] < x["b"]                                       # noqa: E731
    for m in ("random", "sobol", "lhs"):
        s = sc.sample(ps, 20, m, 2, accept=acc)
        assert len(s) == 20 and all(acc(x) for x in s) and s.rejected > 0, m
    g = sc.sample(ps, 16, "grid", accept=acc)
    assert len(g) == 6 and g.rejected == 10                           # 4 x 4, strictly above the diagonal
    assert sc.sample(ps, 20, "random", 2, accept=acc)[:10] == sc.sample(ps, 10, "random", 2, accept=acc)
    with pytest.raises(ValueError, match="reject"):
        sc.sample(ps, 5, "random", accept=lambda x: False)


def test_refine_points():
    ps = [sc.parse_param("a=0:1"), sc.parse_param("b=1:100:log"), sc.parse_param("c=1,2,3")]
    rows = [{"index": 4, "params": {"a": 0.2, "b": 10.0, "c": 2.0}}, {"index": 9, "params": {"a": 0.9, "b": 50.0, "c": 3.0}}]
    pts = sc.refine_points(ps, rows, 40, width=0.05, seed=3)
    assert len(pts) == 40 and {k for _, k in pts} == {4, 9}
    for x, k in pts:
        src = rows[0] if k == 4 else rows[1]
        assert 0 <= x["a"] <= 1 and 1 <= x["b"] <= 100 and x["c"] == src["params"]["c"]
        assert abs(x["a"] - src["params"]["a"]) < 0.3
    assert pts == sc.refine_points(ps, rows, 40, width=0.05, seed=3)
    assert sc.refine_points(ps, [], 10) == []


# ------------------------------------------------------------------ run_scan: refinement and extension
def toy(values, i):
    return "ok", {"y": values["a"] ** 2}, {}


def test_run_scan_refines_around_the_points_that_satisfy_a_condition(tmp_path):
    ps = [sc.parse_param("a=0:1")]
    pts = sc.sample(ps, 10, "random", 1)
    more = lambda rows: sc.refine_points(ps, [r for r in rows if r["obs"]["y"] < 0.04], 6, 0.02, 1)  # noqa: E731
    res = sc.run_scan(tmp_path / "s", {"method": "random"}, ps, pts, toy, refine=more)
    rows = sc.read_rows(tmp_path / "s" / "points.jsonl")
    assert res["points"] == len(rows) == 16 and res["refine_points"] == 6
    new = [r for r in rows if r["index"] >= 10]
    assert all("refine_of" in r["info"] and r["params"]["a"] < 0.3 for r in new)


def test_a_finished_scan_gets_more_points_with_random_and_sobol(tmp_path):
    ps = [sc.parse_param("a=0:1")]
    for m in ("random", "sobol"):
        d = tmp_path / m
        sc.run_scan(d, {"method": m, "seed": 1}, ps, sc.sample(ps, 4, m, 1), toy)
        with pytest.raises(ValueError, match="at least"):
            sc.run_scan(d, {"method": m, "seed": 1}, ps, sc.sample(ps, 3, m, 1), toy, resume=True)
        calls = []
        res = sc.run_scan(d, {"method": m, "seed": 1}, ps, sc.sample(ps, 7, m, 1),
                          lambda v, i: (calls.append(i), toy(v, i))[1], resume=True)
        assert calls == [4, 5, 6] and res["done"] == 7
        with pytest.raises(ValueError, match="first ones"):           # another seed: other points
            sc.run_scan(d, {"method": m, "seed": 1}, ps, sc.sample(ps, 9, m, 2), toy, resume=True)
    d = tmp_path / "lhs"
    sc.run_scan(d, {"method": "lhs", "seed": 1}, ps, sc.sample(ps, 4, "lhs", 1), toy)
    with pytest.raises(ValueError, match="another configuration"):
        sc.run_scan(d, {"method": "lhs", "seed": 1}, ps, sc.sample(ps, 6, "lhs", 1), toy, resume=True)


# ------------------------------------------------------------------ the Evaluator with a fake SPheno
@pytest.mark.posix_shell
def test_evaluator_with_relations_slha_columns_and_conditions(ws, tmp_path):  # noqa: F811
    spec = {"relations": rl.parse_relations(["MINPAR.1=x/2"]), "require": rl.parse_require(["x < 1.6"]),
            "slha": rl.parse_slha(["lfv=FlavorKitLFV.701", "MASS.1001"])}
    ev = sc.Evaluator(str(SCOTO), MODEL, ws, ("spheno",), [], tmp_path / "w", rules=spec, scanned=["x"])
    st, obs, _ = ev({"x": 1.0}, 0)
    assert st == "ok" and obs["MINPAR.1"] == 0.5 and obs["m(etR)"] == pytest.approx(500.0)
    assert obs["lfv"] == pytest.approx(0.5e-13) and obs["slha:MASS.1001"] == pytest.approx(500.0)
    assert "x" not in (tmp_path / "w" / "LesHouches.in.ScotogenicHM").read_text(encoding="utf-8")
    st, obs, _ = ev({"x": 1.8}, 1)
    assert st == "condition_failed" and obs == {"MINPAR.1": 0.9}
    with pytest.raises(ValueError, match="relation"):                  # x is not a parameter, and nothing uses y
        sc.Evaluator(str(SCOTO), MODEL, ws, ("spheno",), [], tmp_path / "w2", rules=spec, scanned=["x", "y"])


@pytest.mark.posix_shell
def test_evaluator_tunes_a_parameter(ws, tmp_path):  # noqa: F811
    """The fake SPheno gives m(etR) = 1000 MINPAR.1: solve MINPAR.1 for m(etR) = 345 at every point."""
    spec = {"tune": rl.parse_tune("MINPAR.1=0.1:0.8:m(etR)=345", 1e-6)}
    ev = sc.Evaluator(str(SCOTO), MODEL, ws, ("spheno",), [], tmp_path / "w", rules=spec, scanned=["MINPAR.2"])
    st, obs, info = ev({"MINPAR.2": 0.3}, 0)
    assert st == "ok" and obs["MINPAR.1"] == pytest.approx(0.345) and obs["m(etR)"] == pytest.approx(345.0)
    assert 2 <= info["tune_evals"] <= 8
    ev = sc.Evaluator(str(SCOTO), MODEL, ws, ("spheno",), [], tmp_path / "w2",
                      rules={"tune": rl.parse_tune("MINPAR.1=0.1:0.3:m(etR)=345")}, scanned=["MINPAR.2"])
    st, _, _ = ev({"MINPAR.2": 0.3}, 0)
    assert st.startswith("tune_failed: no solution")


# ------------------------------------------------------------------ the command
@pytest.fixture
def cli(ws, monkeypatch, tmp_path):  # noqa: F811
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    monkeypatch.chdir(ws.root)
    return hm, ws.root / "results" / "ScotogenicHM" / "scan"


@pytest.mark.posix_shell
def test_scan_command_with_rules_output_refine_and_more_points(cli, capsys):
    hm, res = cli
    args = ["scan", str(SCOTO), "--param", "x=0.2:1.6", "--tie", "MINPAR.1=x/2", "--require", "x > 0.9",
            "--slha", "MASS.1001", "--method", "sobol", "--points", "6", "--label", "r1", "--output",
            "exchange/r1.csv", "--column", "m(etR)", "--column", "slha:MASS.1001", "--column", "MINPAR.1", "--json"]
    assert hm.main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] == 6 and out["output_rows"] == 6
    text = (res.parent.parent.parent / "exchange" / "r1.csv").read_text(encoding="utf-8").splitlines()
    assert text[0] == "index,x,m(etR),slha:MASS.1001,MINPAR.1,status" and len(text) == 7
    first = text[1].split(",")
    assert float(first[2]) == pytest.approx(500 * float(first[1]), rel=1e-4) and first[-1] == "ok"   # awk: 6 digits
    cfg = json.loads((res / "r1" / "scan.json").read_text(encoding="utf-8"))
    assert cfg["relations"] == {"MINPAR.1": "x/2"} and cfg["require"] == ["x > 0.9"] and cfg["rejected"] > 0
    # more points for the same scan (sobol): only the new ones run
    assert hm.main(args[:args.index("--points") + 1] + ["9"] + args[args.index("--points") + 2:] + ["--resume"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["done"] == 9 and out["output_rows"] == 9
    # refinement around m(etR) < 300
    assert hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.8", "--points", "8", "--label", "r2",
                    "--refine", "m(etR)<300", "--refine-points", "5", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["refine_points"] == 5 and out["done"] == 13
    rows = sc.read_rows(res / "r2" / "points.jsonl")
    assert all(r["params"]["MINPAR.1"] < 0.45 for r in rows if r["index"] >= 8)
    # --output without the EFT chain needs columns; discrete values with fit are refused
    assert hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.8", "--points", "2", "--label", "r3",
                    "--output", "exchange/r3.csv"]) == 2
    assert "--column" in capsys.readouterr().err


@pytest.mark.posix_shell
def test_scan_with_one_value_and_with_tune_alone(cli, capsys):
    """--param NAME=v runs one point; --tune with no parameter runs the point of --point and solves the tuned
    parameter there (the fake SPheno gives m(etR) = 1000 MINPAR.1); without --tune, no parameters is an error."""
    hm, res = cli
    assert hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.3", "--label", "one", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] == 1
    rows = sc.read_rows(res / "one" / "points.jsonl")
    assert len(rows) == 1 and rows[0]["obs"]["m(etR)"] == pytest.approx(300.0, rel=1e-4)
    assert hm.main(["scan", str(SCOTO), "--tune", "MINPAR.1=0.1:0.8:m(etR)=345", "--tune-tol", "1e-6",
                    "--label", "t", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] == 1
    rows = sc.read_rows(res / "t" / "points.jsonl")
    assert len(rows) == 1 and rows[0]["params"] == {}
    assert rows[0]["obs"]["MINPAR.1"] == pytest.approx(0.345) and rows[0]["obs"]["m(etR)"] == pytest.approx(345.0)
    cfg = json.loads((res / "t" / "scan.json").read_text(encoding="utf-8"))
    assert cfg["params"] == [] and cfg["tune"]["param"] == "MINPAR.1"
    assert hm.main(["scan", str(SCOTO), "--tune", "MINPAR.1=0.1:0.8:m(etR)=345", "--refine", "m(etR)<400",
                    "--label", "t2"]) == 2
    assert "--tune alone" in capsys.readouterr().err
    assert hm.main(["scan", str(SCOTO), "--label", "none"]) == 2
    assert "No parameters to scan" in capsys.readouterr().err


@pytest.mark.posix_shell
def test_scan_without_the_eft_chain_in_parallel(cli, capsys, monkeypatch):
    hm, res = cli
    monkeypatch.delenv("HEPMATE_SPHENO_SHARED", raising=False)
    assert hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.8", "--points", "8", "--label", "j",
                    "--jobs", "3", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["jobs"] == 3 and out["ok"] == 8
    work = res / "j" / "work"
    assert (work / "spheno").is_dir() and (work / "w1" / "spheno").is_dir() and (work / "w2" / "spheno").is_dir()
    rows = sc.read_rows(res / "j" / "points.jsonl")
    assert all(r["obs"]["m(etR)"] == pytest.approx(1000 * r["params"]["MINPAR.1"], rel=1e-4) for r in rows)


@pytest.mark.posix_shell
def test_fit_with_a_relation_writes_the_point_without_the_variable(ws, tmp_path, monkeypatch, capsys):  # noqa: F811
    """fit over a variable of the run x with MINPAR.1 = x/2: the best point has lambda1 (the input of MINPAR.1),
    not x."""
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + "\nfit:\n  params: {x: [0.2, 1.8]}\n  relations: {MINPAR.1: x/2}\n"
                    "  data:\n    - {observable: m(etR), value: 400, sigma: 5}\n", encoding="utf-8")
    rc = hm.main(["fit", str(spec), "--label", "f1", "--max-evals", "40", "--json"])
    cap = capsys.readouterr()
    assert rc == 0, cap.err[-2000:]
    res = json.loads(cap.out)
    assert res["best"]["params"]["x"] == pytest.approx(0.8, abs=0.03)
    pb = res["point_block"]
    assert "x" not in pb["values"] and pb["values"]["lambda1"] == pytest.approx(0.4, abs=0.015)
    assert json.loads((ws.root / "results" / "ScotogenicHM" / "fit" / "f1" / "fit.json").read_text(
        encoding="utf-8"))["relations"] == {"MINPAR.1": "x/2"}


def test_numbers_of_the_output_file():
    """--output writes the shortest text that gives back the same double (no 330.77436999999998)."""
    assert sc._num(330.77437) == "330.77437" and float(sc._num(0.1 + 0.2)) == 0.1 + 0.2
    assert sc._num(-4.77433492e-11) == "-4.77433492e-11" and sc._num("2") == "2.0"
    assert sc._num(None) == sc._num(float("nan")) == sc._num("x") == ""
    assert sc._num(1.23456789, "%.3g") == "1.23"
