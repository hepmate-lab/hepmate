"""hepmate.params: the parameters: block (point in the names of the Lagrangian) and its two chains."""
import copy
import json
import stat
from pathlib import Path

import numpy as np
import pytest
import yaml

from hepmate import load_model
from hepmate import params as pm
from hepmate import scan as sc
from hepmate.steps import matchete as mt
from hepmate.steps import spheno as sp
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"                    # point in parameters:
SCOTO_SLHA = ROOT / "tests" / "data" / "scotogenic_slha.yaml"    # the same point as SLHA entries (old form)
TRIPLET = ROOT / "examples" / "scoto_triplet.yaml"
ZEEBABU = ROOT / "tests" / "data" / "zeebabu.yaml"                # f_ZB antisymmetric, g_ZB symmetric


@pytest.fixture(autouse=True)
def _english_ui(_spanish_ui):
    """The error tests match English words."""
    from hepmate import i18n
    i18n.set_language("en")
    yield


def as_dict(assignments):
    return {(b, tuple(k)): float(v) for b, k, v in assignments}


@pytest.fixture(scope="module")
def model():
    return load_model(str(SCOTO))


def model_with(tmp_path, base, change):
    """A copy of the YAML ``base`` with ``change(dict)`` applied."""
    d = yaml.safe_load(Path(base).read_text(encoding="utf-8"))
    change(d)
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return load_model(str(p))


# ------------------------------------------------------------------ same SPheno input as the SLHA form
@pytest.mark.parametrize("eft_point", [False, True])
def test_parameters_give_the_same_spheno_input(model, eft_point):
    new = as_dict(sp.yaml_assignments(model, eft_point))
    old = as_dict(sp.yaml_assignments(load_model(str(SCOTO_SLHA)), eft_point))
    assert new == old


def test_same_input_file(model, tmp_path):
    tpl = tmp_path / "LesHouches.in.tpl"
    tpl.write_text("Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\n", encoding="utf-8")
    a = sp.prepare_input("X", tmp_path, sp.yaml_assignments(model), out=tmp_path / "a", template=tpl, model=model)
    m_old = load_model(str(SCOTO_SLHA))
    b = sp.prepare_input("X", tmp_path, sp.yaml_assignments(m_old), out=tmp_path / "b", template=tpl, model=m_old)
    from hepmate import slha
    assert slha.parse(a.read_text(encoding="utf-8")).blocks == slha.parse(b.read_text(encoding="utf-8")).blocks
    assert "Block IMYNIN" in a.read_text(encoding="utf-8") and "IMMNIN" not in a.read_text(encoding="utf-8")   # IM only when needed


def test_split_model_translates_like_the_slha_form(tmp_path):
    """Scotogenic with a Z2-odd triplet: M_Sigma and y_Sigma are split into generations for SARAH."""
    old = load_model(str(TRIPLET))
    inp = old.sarah["spheno"]["input"]
    ms = [[inp["MSIN"][f"{i} {j}"] for j in (1, 2, 3)] for i in (1, 2, 3)]
    ys = [[inp["YSIN"][f"{i} {j}"] for j in (1, 2, 3)] for i in (1, 2, 3)]

    def change(d):
        s = d["sarah"]["spheno"]["input"]
        mp = s.pop("MINPAR")
        s.pop("MSIN"), s.pop("YSIN")
        d["parameters"] = {"lambda1": mp[1], "lambda2": mp[2], "lambda3": mp[3], "lambda4": mp[4],
                           "lambda5": mp[5], "mu_eta2": mp[6], "M_Sigma": ms, "y_Sigma": ys}
    new = model_with(tmp_path, TRIPLET, change)
    from hepmate.split import translate
    a = as_dict(translate(new, sp.yaml_assignments(new)))
    b = as_dict(translate(old, sp.yaml_assignments(old)))
    assert a == b


# ------------------------------------------------------------------ precedence and overrides
def test_input_overrides_parameters_and_is_reported(tmp_path):
    def change(d):
        d["sarah"]["spheno"]["input"]["MINPAR"] = {5: 2.0e-10, 1: 0.25}
    m = model_with(tmp_path, SCOTO, change)
    a = as_dict(sp.yaml_assignments(m))
    assert a[("MINPAR", (5,))] == 2.0e-10
    assert sp.parameter_overrides(m) == [("MINPAR", (5,), 1.0e-10, 2.0e-10)]   # 1: same value, not reported


def test_no_parameters_block_is_the_old_behaviour():
    m = load_model(str(SCOTO_SLHA))
    assert m.parameters == {} and pm.slha_assignments(m) == [] and sp.parameter_overrides(m) == []


# ------------------------------------------------------------------ errors
@pytest.mark.parametrize("block, words", [
    ({"mu_H2": 1.0}, "tadpole"),
    ({"Y_e": 1.0}, "SM"),
    ({"lambda7": 1.0}, "unknown"),
    ({"lambda5": "1e-10+1e-11i"}, "real"),
    ({"lambda5": [1, 2]}, "one number"),
    ({"M_N": [[300, 1, 0], [0, 400, 0], [0, 0, 500]]}, "symmetric"),
    ({"y_N": [[1, 2], [3, 4]]}, "shape"),
    ({"y_N": "abc"}, "Bad number"),
])
def test_read_errors(model, block, words):
    with pytest.raises(ValueError, match=words):
        pm.read(model, block)


def test_specs(model):
    s = pm.specs(model)
    assert (s["lambda5"].kind, s["lambda5"].minpar, s["lambda5"].real) == ("minpar", 5, True)
    assert (s["mu_eta2"].kind, s["mu_eta2"].minpar) == ("minpar", 6)
    assert s["mu_H2"].kind == "tadpole" and s["Y_u"].kind == "sm" and s["lambda1"].kind == "minpar"
    y = s["y_N"]
    assert (y.kind, y.block, y.dims, y.real, y.symmetric, y.fields) == ("matrix", "YN", (3, 3), False, False, ("N", "L"))
    assert s["M_N"].symmetric and s["M_N"].block == "MN"


# ------------------------------------------------------------------ names in scans and fits
@pytest.mark.parametrize("name, expected", [
    ("lambda5", [("MINPAR", (5,))]),
    ("mu_eta2", [("MINPAR", (6,))]),
    ("y_N[1,2]", [("YNIN", (1, 2))]),
    ("y_N[ 3 , 1 ]", [("YNIN", (3, 1))]),
    ("Re(y_N[1,2])", [("YNIN", (1, 2))]),
    ("Im(y_N[1,2])", [("IMYNIN", (1, 2))]),
    ("M_N[2]", [("MNIN", (2, 2))]),
    ("M_N[2,1]", [("MNIN", (1, 2))]),
])
def test_entries(model, name, expected):
    assert pm.entries(model, name) == expected


@pytest.mark.parametrize("name, words", [
    ("Im(lambda5)", "real"), ("y_N[1]", "indices"), ("y_N[1,4]", "range"), ("lambda5[1]", "no generation"),
    ("mu_H2", "tadpole"), ("y_N[1,2", "Bad parameter"), ("Im(y_N[1,2]", "Bad parameter"), ("foo", "Unknown"),
])
def test_entries_errors(model, name, words):
    with pytest.raises(ValueError, match=words):
        pm.entries(model, name)


def test_is_lagrangian_name():
    assert not pm.is_lagrangian_name("MINPAR.5") and not pm.is_lagrangian_name("MNIN.1.1")
    assert pm.is_lagrangian_name("lambda5") and pm.is_lagrangian_name("y_N[1,2]") and pm.is_lagrangian_name("Im(y_N[1,2])")


def test_scan_params_with_lagrangian_names(model):
    p = sc.parse_param("y_N[1,2]=1e-3:1:log")
    assert (p.name, p.lo, p.hi, p.log) == ("y_N[1,2]", 1e-3, 1.0, True)
    assert sc.parse_param("Im(y_N[1,2])=-1e-2:1e-2").name == "Im(y_N[1,2])"
    ps = sc.params_from_yaml({"lambda5": [1e-11, 1e-9, "log"], "M_N[1]": [200, 3000]})
    sc.check_names(model, ps)
    with pytest.raises(ValueError):
        sc.check_names(model, [sc.Param("mu_H2", 1, 2)])
    with pytest.raises(ValueError):
        sc.Param("y_N[1,2", 1, 2)


def test_set_value(model):
    v = pm.read(model)
    w = pm.set_value(model, v, "y_N[1,2]", 0.5)
    assert w["y_N"][0, 1] == pytest.approx(0.5 + 1.28434e-3j) and v["y_N"][0, 1].real == pytest.approx(-2.06998e-2)
    w = pm.set_value(model, w, "Im(y_N[1,2])", 0.0)
    assert w["y_N"][0, 1] == 0.5
    w = pm.set_value(model, v, "M_N[1,2]", 7.0)
    assert w["M_N"][0, 1] == w["M_N"][1, 0] == 7.0
    w = pm.set_value(model, v, "M_N[3]", 9.0)
    assert w["M_N"][2, 2] == 9.0
    w = pm.set_value(model, v, "lambda5", 2e-10)
    assert w["lambda5"] == 2e-10 and v["lambda5"] == 1e-10


def test_sarah_index_order_differs_from_yaml(tmp_path):
    """A flavoured scalar comes first in SARAH's index order: the SLHA key is permuted."""
    def change(d):
        for f in d["fields"]:
            if f["name"] == "eta":
                f["gen"] = 2
        d["parameters"] = {"y_N": np.arange(18).reshape(3, 3, 2).tolist()}
    m = model_with(tmp_path, SCOTO, change)
    s = pm.specs(m)["y_N"]
    assert s.fields == ("N", "L", "eta") and s.dims == (3, 3, 2) and s.perm == (2, 0, 1)
    a = as_dict(pm.slha_assignments(m))
    assert a[("YNIN", (2, 1, 3))] == np.arange(18).reshape(3, 3, 2)[0, 2, 1]      # y_N[N=1, L=3, eta=2]
    assert pm.entries(m, "y_N[1,3,2]") == [("YNIN", (2, 1, 3))]


@pytest.mark.posix_shell
def test_evaluator_with_lagrangian_names(tmp_path):
    fake = "#!/bin/sh\nexport LC_ALL=C\ncp \"$1\" \"$(dirname \"$2\")/sent.in\"\nprintf 'Block MASS\\n 25 1.25E+02 # hh_1\\n' > \"$2\"\n"
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(
        "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\n", encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(fake, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ws = Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")
    m = load_model(str(SCOTO))
    ev = sc.Evaluator(str(SCOTO), m, ws, ("spheno",), [], tmp_path / "w")
    status, _, _ = ev({"lambda5": 3e-10, "y_N[2,1]": 0.7, "Im(y_N[1,1])": 0.01, "M_N[1,2]": 5.0}, 0)
    assert status == "ok"
    from hepmate import slha
    blocks = slha.parse((tmp_path / "w" / "sent.in").read_text(encoding="utf-8")).blocks
    assert blocks["MINPAR"][(5,)] == pytest.approx(3e-10)
    assert blocks["YNIN"][(2, 1)] == pytest.approx(0.7) and blocks["IMYNIN"][(2, 1)] == 0
    assert blocks["IMYNIN"][(1, 1)] == pytest.approx(0.01) and blocks["MNIN"][(1, 2)] == 5.0
    assert blocks["MNIN"][(2, 1)] == 5.0          # SARAH's SPheno reads the matrix as given: both halves
    assert blocks["MODSEL"][(5,)] == 2


# ------------------------------------------------------------------ Takagi and the EFT point
def random_symmetric(n, seed):
    r = np.random.default_rng(seed)
    a = r.normal(size=(n, n)) + 1j * r.normal(size=(n, n))
    return a + a.T


@pytest.mark.parametrize("B", [
    random_symmetric(3, 1), random_symmetric(3, 2),
    np.diag([300.0, -400.0, 500j]),                                  # diagonal: order kept, phases removed
    np.array([[1000, 0, 0], [0, 0, 1000], [0, 1000, 0]], dtype=complex),   # degenerate pair (pseudo-Dirac)
    np.array([[0, 0, 0], [0, 1, 2], [0, 2, 1]], dtype=complex),      # a zero mass
])
def test_takagi(B):
    U, m = pm.takagi(B)
    assert np.allclose(U.conj().T @ U, np.eye(3))
    assert np.allclose(U.T @ B @ U, np.diag(m), atol=1e-9 * np.max(np.abs(B)))
    assert np.all(m >= 0)
    assert np.allclose(np.sort(m), np.sort(np.linalg.svd(B, compute_uv=False)))


def test_takagi_diagonal_keeps_order():
    U, m = pm.takagi(np.diag([300.0, -400.0, 200.0]))
    assert list(m) == [300.0, 400.0, 200.0] and np.allclose(U, np.diag([1, -1j, 1]))


def tev_point(model):
    """The whole 'tev' point of the example as a plain parameters: block."""
    return {**model.parameters, **model.points["tev"]}


def eft_model(tmp_path, params):
    def change(d):
        d["matchete"].pop("point")
        d.pop("points")
        d["parameters"] = params
    return model_with(tmp_path, SCOTO, change)


def test_eft_point_from_parameters_equals_named_and_legacy_point(model, tmp_path):
    ref, scale = mt.point(model)                        # matchete.point: tev (a named point)
    legacy, scale_l = mt.point(load_model(str(SCOTO_SLHA)))   # matchete.point as a dictionary (old form)
    m = eft_model(tmp_path, tev_point(model))
    assert mt.point_source(m) == "parameters" and mt.point_source(model) == "points.tev"
    assert mt.point_source(load_model(str(SCOTO_SLHA))) == "matchete.point"
    vals, scale2 = mt.point(m)
    assert scale2 == scale == scale_l and "lambda1" not in vals and set(vals) == set(ref) == set(legacy)
    for k in ref:
        for other in (vals, legacy):
            assert np.allclose(np.asarray(other[k], dtype=complex), np.asarray(ref[k], dtype=complex))
    assert pm.sm_only(m, m.parameters) == ["lambda1"]


def test_eft_point_non_diagonal_majorana_mass(model, tmp_path):
    """M_N given in a non-diagonal basis: Takagi to the mass basis, y_N rotated; the Weinberg operator
    (analytic one-loop formula, basis independent) and the masses are those of the diagonal point."""
    pt = tev_point(model)
    D = np.array([1000.0, 2000.0, 3000.0])
    y = np.array(pm.number(pt["y_N"]), dtype=complex)
    r = np.random.default_rng(5)
    Q, _ = np.linalg.qr(r.normal(size=(3, 3)) + 1j * r.normal(size=(3, 3)))
    # flavour basis: N' = Q^T-rotated, M_flav = Q* D Q^dagger (so Q^T M_flav Q = D), y_flav = Q* y
    # (the YAML's mass term is -(-1/2) M N N: B = M)
    Mf = Q.conj() @ np.diag(D) @ Q.conj().T
    yf = Q.conj() @ y
    tostr = lambda z: f"{z.real:.17g}{z.imag:+.17g}i"
    m = eft_model(tmp_path, {**{k: v for k, v in pt.items() if k not in ("M_N", "y_N")},
                             "M_N": [[tostr(z) for z in row] for row in Mf],
                             "y_N": [[tostr(z) for z in row] for row in yf]})
    vals, _ = mt.point(m)
    ref, _ = mt.point(model)
    assert np.allclose(vals["MNh"], D)
    lam5, meta = ref["lambda5"].real if isinstance(ref["lambda5"], complex) else ref["lambda5"], ref["Meta"]
    a = mt.scotogenic_weinberg(lam5, vals["yN"], vals["MNh"], meta)
    b = mt.scotogenic_weinberg(lam5, ref["yN"], ref["MNh"], meta)
    assert np.allclose(a, b, rtol=1e-10, atol=1e-12 * np.max(np.abs(b)))


def test_eft_point_negative_majorana_mass_is_rephased(model, tmp_path):
    """A negative diagonal entry: |M| as the mass and a phase -i in the Yukawa row (before: |M| only)."""
    pt = dict(tev_point(model))
    m = eft_model(tmp_path, {**pt, "M_N": [1000, -2000, 3000]})
    vals, _ = mt.point(m)
    ref, _ = mt.point(model)
    assert vals["MNh"] == [1000.0, 2000.0, 3000.0]
    y, y0 = np.array(vals["yN"]), np.array(ref["yN"], dtype=complex)
    assert np.allclose(y[1], -1j * y0[1]) and np.allclose(y[[0, 2]], y0[[0, 2]])


@pytest.mark.posix_shell
def test_scan_and_plot_commands_with_lagrangian_names(tmp_path, monkeypatch, capsys):
    import hepmate.__main__ as hm
    fake = ("#!/bin/sh\nexport LC_ALL=C\n"
            "v=$(awk '/^Block MINPAR/{f=1;next} /^Block/{f=0} f&&$1==5{print $2}' \"$1\")\n"
            "printf 'Block MASS\\n 25 1.25E+02 # hh_1\\n 1001 %s # etR\\n' \"$(awk \"BEGIN{print $v*1e12}\")\" > \"$2\"\n")
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(
        "Block MODSEL\n 1 1\nBlock MINPAR\n 5 8.0E-11 # lambda5Input\n", encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(fake, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ws = Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    rc = hm.main(["scan", str(SCOTO), "--param", "lambda5=1e-11:1e-10", "--param", "M_N[1]=200:1000",
                  "--points", "3", "--method", "grid", "--label", "p1", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["ok"] == 4
    import csv
    f = ws.root / "results" / "ScotogenicHM" / "scan" / "p1" / "points.csv"
    assert f.read_text(encoding="utf-8").startswith("index,lambda5,M_N[1],status")
    rows = list(csv.DictReader(f.open(encoding="utf-8")))
    assert {round(float(r["m(etR)"])) for r in rows} == {10, 100}               # m(etR) = 1e12 lambda5
    rc = hm.main(["scan", str(SCOTO), "--param", "mu_H2=1:2", "--points", "2", "--label", "p2"])
    assert rc == 2 and "tadpole" in capsys.readouterr().err
    rc = hm.main(["plot", str(SCOTO), "p1", "--x", "lambda5", "--y", "m(etR)", "--where", "M_N[1]<500"])
    assert rc == 0


# ------------------------------------------------------------------ named points
def test_point_names_and_base(model):
    assert pm.point_names(model) == ["base", "tev"]
    assert pm.check_point(model, None) == pm.check_point(model, "") == "base"
    assert pm.eft_point(model) == "tev" and pm.eft_point(load_model(str(SCOTO_SLHA))) == "matchete"
    with pytest.raises(ValueError, match="Unknown point 'nope'"):
        pm.check_point(model, "nope")


def test_point_changes_only_what_it_lists(model):
    base, tev = pm.read(model), pm.read(model, point="tev")
    assert set(base) == set(tev)
    assert tev["lambda5"] == 1e-9 and tev["mu_eta2"] == 2.5e7 and list(np.diag(tev["M_N"]).real) == [1000, 2000, 3000]
    assert np.array_equal(tev["y_N"], base["y_N"]) and tev["lambda1"] == base["lambda1"]
    assert base["lambda5"] == 1e-10 and list(np.diag(base["M_N"]).real) == [300, 400, 500]     # the base is untouched
    assert pm.read(model, point="base").keys() == base.keys()


def test_point_with_single_elements(model, tmp_path):
    def change(d):
        d["points"]["x"] = {"M_N[2]": 700, "Im(y_N[1,2])": 0.5, "y_N[3,1]": 2.0, "lambda5": 3e-11}
    m = model_with(tmp_path, SCOTO, change)
    v = pm.read(m, point="x")
    assert np.diag(v["M_N"]).real.tolist() == [300, 700, 500]
    assert v["y_N"][0, 1] == complex(-2.06998e-2, 0.5) and v["y_N"][2, 0] == complex(2.0, 4.17182e-2)
    assert v["lambda5"] == 3e-11
    assert as_dict(sp.yaml_assignments(m, point="x"))[("MNIN", (2, 2))] == 700


def test_point_errors(tmp_path):
    def bad(entry, match):
        def change(d):
            d["points"]["bad"] = entry
        m = model_with(tmp_path, SCOTO, change)
        with pytest.raises(ValueError, match=match):
            pm.read(m, point="bad")
    bad({"nope": 1}, "points.bad: unknown name 'nope'")
    bad({"mu_H2": 1.0}, "tadpole")
    bad({"Y_e": 0.1}, "SM parameter")
    bad({"M_N[1]": "1+2i"}, "one real number")
    bad({"M_N[4]": 1}, "out of range")
    bad({"y_N": [[1, 2], [3, 4]]}, "shape")
    bad({"lambda5": "0.1+0.1i"}, "real")


def test_spheno_input_of_a_point_and_of_the_eft_chain(model):
    tev = as_dict(sp.yaml_assignments(model, point="tev"))
    eft = as_dict(sp.yaml_assignments(model, True))
    assert tev == eft                                             # the EFT chain works at 'tev'
    base = as_dict(sp.yaml_assignments(model))
    assert base[("MNIN", (1, 1))] == 300 and tev[("MNIN", (1, 1))] == 1000
    assert tev[("MINPAR", (6,))] == 2.5e7 and tev[("MINPAR", (5,))] == 1e-9 and tev[("MINPAR", (1,))] == 0.25
    assert tev[("YNIN", (2, 1))] == base[("YNIN", (2, 1))]
    assert tev[("SPHENOINPUT", (55,))] == 1                       # the switches are global
    with pytest.raises(ValueError, match="alternatives"):
        sp.yaml_assignments(model, True, "tev")
    with pytest.raises(ValueError, match="Unknown point"):
        sp.yaml_assignments(model, point="nope")


def test_legacy_eft_point_still_works(tmp_path):
    old = load_model(str(SCOTO_SLHA))
    a = as_dict(sp.yaml_assignments(old, True))
    new = load_model(str(SCOTO))
    b = as_dict(sp.yaml_assignments(new, True))
    assert a[("MNIN", (3, 3))] == b[("MNIN", (3, 3))] == 3000 and a[("MINPAR", (5,))] == b[("MINPAR", (5,))]
    keep = ("YNIN", "IMYNIN", "MINPAR", "MNIN")
    assert {k: v for k, v in a.items() if k[0] in keep} == {k: v for k, v in b.items() if k[0] in keep}

    def mixed(d):
        d["sarah"]["spheno"]["matchete_input"] = {"MINPAR": {5: 1e-9}}
    with pytest.raises(ValueError, match="old form"):
        sp.yaml_assignments(model_with(tmp_path, SCOTO, mixed), True)


def test_spheno_input_overrides_are_checked_per_point(model, tmp_path):
    def change(d):
        d["sarah"]["spheno"]["input"]["MNIN"] = {"1 1": 1000}       # equal to tev, different from base
    m = model_with(tmp_path, SCOTO, change)
    assert sp.parameter_overrides(m, "tev") == []
    assert [(b, k) for b, k, *_ in sp.parameter_overrides(m)] == [("MNIN", (1, 1))]


def test_pipeline_labels(model):
    from hepmate import pipeline as pl
    assert [pl.point_label(s, model) for s in ("spheno", "micromegas")] == ["base", "base"]
    assert {pl.point_label(s, model) for s in pl.EFT_STAGES} == {"tev"}
    assert pl.point_label("check", model) is None
    assert pl.point_label("matchete", load_model(str(SCOTO_SLHA))) == "matchete"


@pytest.mark.posix_shell
def test_evaluator_works_at_the_requested_point(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(
        "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\n", encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text("#!/bin/sh\ncp \"$1\" \"$(dirname \"$2\")/sent.in\"\nprintf 'Block MASS\\n 25 1.25E+02 # hh_1\\n' > \"$2\"\n", encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ws = Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")
    m = load_model(str(SCOTO))
    ev = sc.Evaluator(str(SCOTO), m, ws, ("spheno",), [], tmp_path / "w", point="tev")
    status, _, _ = ev({"lambda5": 5e-10}, 0)                    # lambda5 scanned, the rest from 'tev'
    assert status == "ok"
    from hepmate import slha
    blocks = slha.parse((tmp_path / "w" / "sent.in").read_text(encoding="utf-8")).blocks
    assert blocks["MINPAR"][(5,)] == pytest.approx(5e-10) and blocks["MINPAR"][(6,)] == pytest.approx(2.5e7)
    assert blocks["MNIN"][(3, 3)] == 3000
    with pytest.raises(ValueError, match="Unknown point"):
        sc.Evaluator(str(SCOTO), m, ws, ("spheno",), [], tmp_path / "w2", point="nope")


def test_cli_rejects_unknown_points_and_conflicts(tmp_path, capsys, monkeypatch):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: None)           # no work folder, wherever the tests run
    d = tmp_path / "SPheno"
    d.mkdir()
    rc = hm.main(["spheno", str(SCOTO), "--run", "--spheno-dir", str(d), "--point", "nope"])
    assert rc == 2 and "'nope'" in capsys.readouterr().err                   # (the CLI picks the UI language itself)
    rc = hm.main(["spheno", str(SCOTO), "--run", "--spheno-dir", str(d), "--point", "tev", "--matchete-point"])
    assert rc == 2 and "--matchete-point" in capsys.readouterr().err
    rc = hm.main(["matchete", str(SCOTO), "--point", "nope"])
    assert rc == 2 and "'nope'" in capsys.readouterr().err


# ------------------------------------------------------------------ symmetric and antisymmetric couplings (Zee-Babu)
@pytest.fixture(scope="module")
def zb():
    return load_model(str(ZEEBABU))


def zb_with(tmp_path, change):
    return model_with(tmp_path, ZEEBABU, change)


def full_input(model, assignments, tmp_path, name="a"):
    """The blocks SPheno would read: a template with every entry of FZBIN and GZBIN at 0 (as SARAH writes it)."""
    tpl = tmp_path / "LesHouches.in.tpl"
    zero = "".join(f" {i} {j} 0.0E+00\n" for i in (1, 2, 3) for j in (1, 2, 3))
    tpl.write_text("Block MODSEL\n 1 1\nBlock FZBIN\n" + zero + "Block GZBIN\n" + zero, encoding="utf-8")
    f = sp.prepare_input("ZeeBabuHM", tmp_path, assignments, out=tmp_path / name, template=tpl, model=model)
    from hepmate import slha
    return slha.parse(f.read_text(encoding="utf-8")).blocks


def matrix(blocks, b):
    re_ = np.array([[blocks[b + "IN"][(i, j)] for j in (1, 2, 3)] for i in (1, 2, 3)], dtype=float)
    im = np.array([[blocks.get("IM" + b + "IN", {}).get((i, j), 0.0) for j in (1, 2, 3)] for i in (1, 2, 3)])
    return re_ + 1j * im


def test_symmetry_from_the_gauge_contraction(zb):
    s = pm.specs(zb)
    assert s["f_ZB"].symmetry == "antisymmetric" and s["f_ZB"].antisymmetric and not s["f_ZB"].symmetric
    assert s["g_ZB"].symmetry == "symmetric" and s["g_ZB"].sign == 1 and s["f_ZB"].sign == -1
    m = load_model(str(ROOT / "tests" / "data" / "models" / "triplet_vev.yaml"))
    yd = [t for t in m.declared if t["coupling"] == "YD"][0]
    assert pm.pair_symmetry(m, yd) == "symmetric"            # L L Delta: SU(2) triplet in the symmetric part
    sc_ = load_model(str(SCOTO))
    assert pm.specs(sc_)["M_N"].symmetric and pm.specs(sc_)["y_N"].symmetry == ""


@pytest.mark.parametrize("rep, partner, expected", [
    ("3", "3", "antisymmetric"),      # epsilon_abc
    ("3", "6b", "symmetric"),
    ("8", "8", "both"),               # f_abc and d_abc
])
def test_symmetry_of_su3_pairs(tmp_path, rep, partner, expected):
    def change(d):
        d["fields"] += [{"name": "X", "spin": "1/2", "gen": 2, "rep": {"SU3c": rep}, "charge": {"U1Y": 0}},
                        {"name": "S", "spin": 0, "rep": {"SU3c": partner}, "charge": {"U1Y": 0}}]
        d["lagrangian"].append({"coupling": "y_X", "fields": ["X", "X", "S"]})
    m = zb_with(tmp_path, change)
    t = [t for t in m.declared if t["coupling"] == "y_X"][0]
    assert pm.pair_symmetry(m, t) == expected
    assert pm.specs(m)["y_X"].symmetry == ("" if expected == "both" else expected)


def test_symmetry_declared_by_hand(tmp_path):
    def octet(sym):
        def change(d):
            d["fields"] += [{"name": "X", "spin": "1/2", "gen": 2, "rep": {"SU3c": "8"}, "charge": {"U1Y": 0}},
                            {"name": "S", "spin": 0, "rep": {"SU3c": "8"}, "charge": {"U1Y": 0}}]
            d["lagrangian"].append({"coupling": "y_X", "fields": ["X", "X", "S"]})
            d["sarah"]["couplings"]["y_X"] = {"symmetry": sym}
        return change
    assert pm.specs(zb_with(tmp_path, octet("antisymmetric")))["y_X"].antisymmetric      # both exist: the user chooses
    assert pm.specs(zb_with(tmp_path, octet("none")))["y_X"].symmetry == ""
    with pytest.raises(ValueError, match="not one of"):
        pm.specs(zb_with(tmp_path, octet("skew")))

    def declare(c, sym):
        def change(d):
            d["sarah"]["couplings"][c]["symmetry"] = sym
        return change
    assert pm.specs(zb_with(tmp_path, declare("f_ZB", "antisymmetric")))["f_ZB"].antisymmetric   # agrees: fine
    for c, sym in (("f_ZB", "symmetric"), ("f_ZB", "none"), ("g_ZB", "antisymmetric")):
        with pytest.raises(ValueError, match="gauge contraction"):
            pm.specs(zb_with(tmp_path, declare(c, sym)))
    def yn(d):
        d["sarah"]["couplings"]["y_N"]["symmetry"] = "symmetric"
    with pytest.raises(ValueError, match="same field twice"):
        pm.specs(model_with(tmp_path, SCOTO, yn))


def test_hermitian_pair_is_not_symmetric(tmp_path):
    """S* S with generations: the same field, conjugated once, is not a symmetric matrix."""
    def change(d):
        d["fields"].append({"name": "S", "spin": 0, "gen": 2, "rep": {"SU3c": "1"}, "charge": {"U1Y": 0}})
        d["lagrangian"].append({"coupling": "mu_S2", "fields": ["S*", "S"]})
    assert pm.specs(zb_with(tmp_path, change))["mu_S2"].symmetry == ""


def test_antisymmetric_matrix_read(zb):
    f = pm.read(zb)["f_ZB"]
    assert np.allclose(f, -f.T) and not np.any(np.diag(f))
    assert f[0, 1] == complex("4.22706e-2+2.61958e-2j")
    upper = pm.read(zb, point="bp2")["f_ZB"]                       # given only by its entries with i < j
    assert np.allclose(upper, -upper.T) and upper[2, 1] == -complex("2.14720e-1+2.36680e-1j")
    g = pm.read(zb)["g_ZB"]
    assert np.array_equal(g, g.T)


@pytest.mark.parametrize("f, words", [
    ([[1, 0.1, 0], [-0.1, 0, 0], [0, 0, 0]], "diagonal must be zero"),
    ([[0, 0.1, 0], [0.1, 0, 0], [0, 0, 0]], r"must be -\[i,j\]"),
    ([0.1, 0.2, 0.3], "shape"),
])
def test_antisymmetric_matrix_errors(zb, f, words):
    with pytest.raises(ValueError, match=words):
        pm.read(zb, {**pm.raw_block(zb), "f_ZB": f})


def test_spheno_input_holds_both_halves(zb, tmp_path):
    """SARAH's SPheno reads FZBIN and GZBIN as given and its vertices use f - f^T and g + g^T: both halves
    of each matrix must be in the input (the SPheno code generated for ZeeBabuHM, read on 8 Dec 2026)."""
    a = sp.yaml_assignments(zb)
    keys = {(b, tuple(k)) for b, k, _ in a}
    assert ("FZBIN", (1, 2)) in keys and ("FZBIN", (2, 1)) not in keys and ("FZBIN", (1, 1)) not in keys
    assert ("GZBIN", (1, 2)) in keys and ("GZBIN", (1, 1)) in keys and ("GZBIN", (2, 1)) not in keys
    blocks = full_input(zb, a, tmp_path)
    v = pm.read(zb)
    assert np.allclose(matrix(blocks, "FZB"), v["f_ZB"]) and np.allclose(matrix(blocks, "GZB"), v["g_ZB"])
    blocks = full_input(zb, sp.yaml_assignments(zb, point="bp2"), tmp_path, "b")
    assert np.allclose(matrix(blocks, "FZB"), pm.read(zb, point="bp2")["f_ZB"])


def test_set_entries_fix_both_halves(zb, tmp_path):
    """--set FZBIN.2.1 (or 1.2, whichever comes last) sets the other half too."""
    a = sp.yaml_assignments(zb) + [sp.parse_assignment("FZBIN.3.2=0.5"), sp.parse_assignment("GZBIN.2.1=0.25")]
    blocks = full_input(zb, a, tmp_path)
    assert blocks["FZBIN"][(3, 2)] == 0.5 and blocks["FZBIN"][(2, 3)] == -0.5
    assert blocks["GZBIN"][(2, 1)] == 0.25 and blocks["GZBIN"][(1, 2)] == 0.25
    with pytest.raises(ValueError, match="antisymmetric"):
        full_input(zb, a + [sp.parse_assignment("FZBIN.2.2=0.1")], tmp_path)
    assert pm.mirror_entries(zb, [("MINPAR", (1,), 0.2)]) == [("MINPAR", (1,), 0.2)]


def test_names_of_antisymmetric_elements(zb):
    assert pm.signed_entries(zb, "f_ZB[1,2]") == [("FZBIN", (1, 2), 1)]
    assert pm.signed_entries(zb, "f_ZB[2,1]") == [("FZBIN", (1, 2), -1)]
    assert pm.signed_entries(zb, "Im(f_ZB[3,1])") == [("IMFZBIN", (1, 3), -1)]
    assert pm.entries(zb, "f_ZB[2,1]") == [("FZBIN", (1, 2))]
    assert pm.signed_entries(zb, "g_ZB[2,1]") == [("GZBIN", (1, 2), 1)]
    for bad in ("f_ZB[2,2]", "f_ZB[2]"):
        with pytest.raises(ValueError):
            pm.entries(zb, bad)
    assert pm.entry_name(zb, "FZBIN", (2, 1)) == "f_ZB[2,1]" and pm.entry_name(zb, "FZBIN", (1, 1)) is None
    assert pm.entry_name(zb, "GZBIN", (2, 2)) == "g_ZB[2]"
    with pytest.raises(ValueError, match="same parameter"):
        sc.check_names(zb, [sc.Param("f_ZB[1,2]", 0, 1), sc.Param("f_ZB[2,1]", 0, 1)])


def test_set_and_get_antisymmetric_elements(zb):
    v = pm.read(zb)
    w = pm.set_value(zb, v, "f_ZB[3,2]", 0.5)
    assert w["f_ZB"][2, 1].real == 0.5 and w["f_ZB"][1, 2].real == -0.5
    assert w["f_ZB"][1, 2].imag == v["f_ZB"][1, 2].imag and w["f_ZB"][2, 1].imag == v["f_ZB"][2, 1].imag
    w = pm.set_value(zb, w, "Im(f_ZB[1,3])", 0.25)
    assert w["f_ZB"][0, 2].imag == 0.25 and w["f_ZB"][2, 0].imag == -0.25
    assert np.allclose(w["f_ZB"], -w["f_ZB"].T)
    assert pm.get_value(zb, w, "f_ZB[2,3]") == -0.5 and pm.get_value(zb, w, "f_ZB[3,2]") == 0.5
    assert pm.get_value(zb, w, "FZBIN.3.2") == 0.5 and pm.get_value(zb, w, "IMFZBIN.3.1") == -0.25
    w = pm.set_value(zb, v, "g_ZB[3,2]", 0.5)
    assert w["g_ZB"][1, 2] == w["g_ZB"][2, 1] and w["g_ZB"][1, 2].real == 0.5


def test_point_with_antisymmetric_elements(tmp_path):
    def change(d):
        d["points"]["x"] = {"f_ZB[2,1]": 0.3, "Im(f_ZB[3,2])": 0.1}
    m = zb_with(tmp_path, change)
    f = pm.read(m, point="x")["f_ZB"]
    base = pm.read(m)["f_ZB"]
    assert f[1, 0] == complex(0.3, base[1, 0].imag) and f[0, 1] == complex(-0.3, base[0, 1].imag)
    assert f[2, 1].imag == 0.1 and f[1, 2].imag == -0.1 and np.allclose(f, -f.T)
    # written back as a named point: elements with i < j, read back to the same matrix
    e = pm.point_entries(m, pm.read(m, point="x"))
    assert e == {"f_ZB[1,2]": -0.3, "Im(f_ZB[2,3])": -0.1}
    back = pm.read(m)
    for k, x in e.items():
        back = pm.set_value(m, back, k, x)
    assert np.allclose(back["f_ZB"], f)
    whole = pm.point_entries(m, pm.read(m, point="bp2"))
    m2 = zb_with(tmp_path, lambda d: d["points"].update({"y": whole}))
    assert np.allclose(pm.read(m2, point="y")["f_ZB"], pm.read(m, point="bp2")["f_ZB"])


@pytest.mark.posix_shell
def test_evaluator_with_antisymmetric_names(tmp_path):
    """A scan sets f_ZB[2,1]: SPheno gets FZBIN 2 1 = value and FZBIN 1 2 = -value."""
    from hepmate.sarah_gen import model_name
    m = load_model(str(ZEEBABU))
    name = model_name(m)
    fake = "#!/bin/sh\nexport LC_ALL=C\ncp \"$1\" \"$(dirname \"$2\")/sent.in\"\nprintf 'Block MASS\\n 25 1.25E+02 # hh_1\\n' > \"$2\"\n"
    spheno = tmp_path / "SPheno"
    (spheno / name / "Input_Files").mkdir(parents=True)
    zero = "".join(f" {i} {j} 0.0E+00\n" for i in (1, 2, 3) for j in (1, 2, 3))
    (spheno / name / "Input_Files" / f"LesHouches.in.{name}").write_text(
        "Block MODSEL\n 1 1\nBlock FZBIN\n" + zero + "Block GZBIN\n" + zero, encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / f"SPheno{name}"
    b.write_text(fake, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ws = Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")
    ev = sc.Evaluator(str(ZEEBABU), m, ws, ("spheno",), [], tmp_path / "w")
    status, _, _ = ev({"f_ZB[2,1]": 0.7, "Im(f_ZB[1,3])": 0.2, "g_ZB[3,2]": 0.4}, 0)
    assert status == "ok"
    from hepmate import slha
    blocks = slha.parse((tmp_path / "w" / "sent.in").read_text(encoding="utf-8")).blocks
    f = matrix(blocks, "FZB")
    assert f[1, 0].real == pytest.approx(0.7) and f[0, 1].real == pytest.approx(-0.7)
    assert f[0, 2].imag == pytest.approx(0.2) and f[2, 0].imag == pytest.approx(-0.2)
    assert np.allclose(f, -f.T) and blocks["GZBIN"][(2, 3)] == blocks["GZBIN"][(3, 2)] == pytest.approx(0.4)
    assert np.allclose(f[1, 2], pm.read(m)["f_ZB"][1, 2])               # the other entries are those of the point


def test_split_refuses_an_antisymmetric_pair(tmp_path):
    """A triplet fermion with generations, twice with a triplet scalar: Lambda^2(3) = 3, antisymmetric."""
    from hepmate.split import for_sarah
    d = yaml.safe_load(TRIPLET.read_text(encoding="utf-8"))
    d["fields"].append({"name": "T", "spin": 0, "rep": {"SU2L": "3"}, "charge": {"U1Y": 0},
                        "sarah": {"components": "{Tp, T0, Tm}"}})
    d["lagrangian"].append({"coupling": "y_T", "fields": ["Sigma", "Sigma", "T"]})
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
    m = load_model(str(p))
    assert pm.pair_symmetry(m, [t for t in m.declared if t["coupling"] == "y_T"][0]) == "antisymmetric"
    with pytest.raises(NotImplementedError, match="symmetric in flavour"):
        for_sarah(m)


def test_parameters_without_a_value(tmp_path):
    """17 Dec 2026: an agent left the Higgs quartic out of parameters:; SPheno took it as 0 and stopped with
    "negative mass squared present". The check and the spheno step name such parameters."""
    vll = ROOT / "examples" / "vll.yaml"
    m = load_model(str(vll))
    assert pm.without_value(m, pm.read(m)) == []
    d = yaml.safe_load(vll.read_text(encoding="utf-8"))
    del d["parameters"]["lambda_H"]
    f = tmp_path / "m.yaml"
    f.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    m = load_model(str(f))
    assert pm.without_value(m, pm.read(m)) == ["lambda_H"]
    # set through sarah.spheno.input / --set instead: not reported
    s = pm.specs(m)["lambda_H"]
    assert s.kind == "minpar"
    assert pm.without_value(m, pm.read(m), [("MINPAR", (s.minpar,), 0.26)]) == []
    # the check reports it, in its JSON and in its summary
    from hepmate.__main__ import main
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main([str(f), "--json", "--lang", "en", "--no-extras"])
    out = json.loads(buf.getvalue())
    assert out["parameters_without_value"] == ["lambda_H"]
    assert any(r["status"] == "warning" and "lambda_H" in r["result"] for r in out["summary"])
