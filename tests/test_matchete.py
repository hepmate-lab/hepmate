"""EFT step (Matchete) with a fake wolframscript that prints a Weinberg operator."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from hepmate.spec import load_model
from hepmate.steps import matchete as mt
from hepmate.workspace import init_workspace, load_workspace
from fakeexe import fake_program

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"
LQ = REPO / "examples" / "leptoquark_s1.yaml"
VLL = REPO / "examples" / "vll.yaml"


def test_model_file():
    text = mt.render_model(load_model(SCOTO))
    assert 'ParentModel["SM"]' in text
    assert "DefineField[Nh, Fermion, Indices->{Flavor}, SelfConjugate->True, Mass->{Heavy, MNh, {Flavor}}];" in text
    assert "DefineField[eta, Scalar, Indices->{SU2L[fund]}, Charges->{U1Y[1/2]}, Mass->{Heavy, Meta}];" in text
    assert "DefineCoupling[yN, Indices->{Flavor, Flavor}];" in text
    assert "DefineCoupling[lambda5, SelfConjugate->True];" in text
    # the lambda5 term with the natural (SARAH) pairing, plus h.c.
    assert "PlusHc[(1/2) lambda5[] Bar@H[i6x0] eta[i6x0] Bar@H[i6x2] eta[i6x2]]" in text
    # Yukawa: two unconjugated doublets contracted with epsilon, Majorana N
    assert "Bar@CG[eps[SU2L],{i10x1,i10x2}] eta[i10x2] Bar@Nh[p10x0]**PL**l[i10x1,p10x1]" in text
    # SM terms and mass terms are not repeated
    assert "Yu" not in text and "mu_H2" not in text and "M_N" not in text and "lambda1" not in text
    assert "FreeLag[Nh, eta]" in text


def test_point():
    vals, scale = mt.point(load_model(SCOTO))
    assert vals["Meta"] == pytest.approx(5000)
    assert vals["MNh"] == [1000, 2000, 3000]
    assert vals["lambda5"] == 1e-9
    assert vals["yN"][0][1] == pytest.approx(-2.06998e-2 + 1.28434e-3j)
    assert scale == 5000


def test_unsupported():
    m = load_model(SCOTO)
    m.fields["eta"].reps["SU2L"] = "3"
    with pytest.raises(mt.Unsupported):
        mt.render_model(m)


def _with_extra_group(group, field_rep=None, u1_charge=None):
    """The Scotogenic model with one more gauge group and a heavy scalar S, charged under it or not."""
    import yaml
    d = yaml.safe_load(SCOTO.read_text(encoding="utf-8"))
    d["gauge"].append(group)
    s = {"name": "S", "spin": 0, "gen": 1, "rep": {"SU3c": "1", "SU2L": "1"}, "charge": {"U1Y": 0},
         "global": {"Z2": 1}, "sarah": {"name": "S"}}
    if field_rep:
        s["rep"][group["name"]] = field_rep
    if u1_charge is not None:
        s["charge"][group["name"]] = u1_charge
    d["fields"].append(s)
    d["lagrangian"].append({"coupling": "mu_S2", "fields": ["S*", "S"]})
    d["parameters"]["mu_S2"] = 4.0e6
    from hepmate.spec import model_from_dict
    return model_from_dict(d)


@pytest.mark.parametrize("group, rep, charge", [
    ({"name": "SU2X", "type": "SU", "N": 2}, "2", None),      # a doublet of an extra SU(2): was written as a singlet
    ({"name": "SU2X", "type": "SU", "N": 2}, None, None),     # an extra SU(2) with no field charged under it
    ({"name": "SU3X", "type": "SU", "N": 3}, None, None),     # a second SU(3) is not color
    ({"name": "U1X", "type": "U1"}, None, 1),                 # a Z' model
])
def test_extra_gauge_group_is_refused(english, group, rep, charge):
    """Matchete's parent model has only the SM gauge group, and Matchete has no one-loop matching of heavy vectors:
    any other gauge group stops the translation instead of giving a model file without it."""
    m = _with_extra_group(group, rep, charge)
    assert mt.extra_gauge_groups(m) == [group["name"]]
    with pytest.raises(mt.Unsupported, match=f"gauge groups beyond the SM \\({group['name']}\\): Matchete does not "
                                             "integrate out heavy vector bosons at one loop"):
        mt.render_model(m)


def test_two_su2_broken_to_the_diagonal_are_extra(english):
    """SU(2)_1 x SU(2)_2 -> SU(2)_L (T3_of a list, examples/rdk.yaml): heavy W', neither SU(2) is the SM one."""
    m = load_model(REPO / "examples" / "rdk.yaml")
    assert mt.extra_gauge_groups(m) == ["SU2_1", "SU2_2"]
    with pytest.raises(mt.Unsupported, match="gauge groups beyond the SM \\(SU2_1, SU2_2\\)"):
        mt.render_model(m)


def test_sm_gauge_groups_are_not_extra():
    for p in (SCOTO, REPO / "tests" / "data" / "zeebabu.yaml"):
        assert mt.extra_gauge_groups(load_model(p)) == []


ZEEBABU = REPO / "tests" / "data" / "zeebabu.yaml"


def test_zeebabu_model_file():
    """Yukawas of two equal SM leptons with a new singlet scalar: f L L h (antisymmetric f, SU(2) with
    epsilon) and g ec ec k* (symmetric g, passed as its hermitian conjugate), with Matchete's
    Bar[CConj[...]] form of a charge-conjugate field."""
    text = mt.render_model(load_model(ZEEBABU))
    assert "DefineField[h, Scalar, Indices->{}, Charges->{U1Y[1]}, Mass->{Heavy, Mh}];" in text
    assert "DefineField[k, Scalar, Indices->{}, Charges->{U1Y[2]}, Mass->{Heavy, Mk}];" in text
    # general matrices: the whole matrix is given (both halves), so the sum over both indices is the YAML one
    assert "DefineCoupling[fZB, Indices->{Flavor, Flavor}];" in text
    assert "DefineCoupling[gZB, Indices->{Flavor, Flavor}];" in text
    # L_a L_b = Bar[CConj[l_a]] l_b; epsilon over the SU(2) indices in the order of the fields; one PlusHc
    assert ("PlusHc[(1) fZB[p13x0,p13x1] Bar@CG[eps[SU2L],{i13x0,i13x1}] h[] "
            "Bar@CConj[l[i13x0,p13x0]]**l[i13x1,p13x1]]") in text
    # g ec_a ec_b k* + h.c. = PlusHc[conj(g)_ab k Bar[CConj[e_a]] e_b]
    assert "PlusHc[(1) Bar@gZB[p14x0,p14x1] k[] Bar@CConj[e[p14x0]]**e[p14x1]]" in text
    assert text.count("fZB[") == 1 and text.count("gZB[") == 1          # no duplicated term
    assert "PlusHc[(1) muZB[] h[] h[] Bar@k[]]" in text
    assert "Ye" not in text and "mu_H2" not in text and "lambda1" not in text
    assert "FreeLag[h, k]" in text


def test_zeebabu_factor_is_conjugated():
    m = load_model(ZEEBABU)
    g = next(t for t in m.declared if t["coupling"] == "g_ZB")
    g["factor"] = "1/2"
    assert "PlusHc[(1/2) Bar@gZB[" in mt.render_model(m)
    g["factor"] = "I"
    assert "PlusHc[Conjugate[I] Bar@gZB[" in mt.render_model(m)


def test_zeebabu_point_whole_matrices():
    """The EFT point holds the whole matrices: f = -f^T (also when the YAML gives only i < j), g = g^T."""
    m = load_model(ZEEBABU)
    for name in ("base", "bp2"):
        vals, scale = mt.point(m, name)
        f, g = np.array(vals["fZB"]), np.array(vals["gZB"])
        assert f.shape == (3, 3) and np.allclose(f, -f.T) and np.allclose(np.diag(f), 0)
        assert abs(f[0, 1]) > 0 and abs(f[1, 2]) > 0
        assert np.allclose(g, g.T) and abs(g[1, 2]) > 0
        assert mt.missing_values(m, vals) == []
    vals, scale = mt.point(m)
    assert vals["Mh"] == pytest.approx(1000) and vals["Mk"] == pytest.approx(3000) and scale == pytest.approx(1000)
    assert vals["fZB"][1][0] == pytest.approx(-(4.22706e-2 + 2.61958e-2j))
    vals, _ = mt.point(m, "bp2")                                   # given by its entries with i < j
    assert vals["fZB"][2][1] == pytest.approx(-(2.14720e-1 + 2.36680e-1j))
    # a scan point: setting f[2,1] sets f[1,2] to minus it, and the EFT point has both
    from hepmate import params as pm
    v = pm.set_value(m, pm.read(m), "f_ZB[2,1]", 0.3)
    vals, _ = mt.point(m, values=v)
    assert vals["fZB"][1][0].real == pytest.approx(0.3) and vals["fZB"][0][1].real == pytest.approx(-0.3)
    v = pm.set_value(m, pm.read(m), "g_ZB[1,3]", 0.2)
    vals, _ = mt.point(m, values=v)
    assert vals["gZB"][0][2].real == pytest.approx(0.2) and vals["gZB"][2][0].real == pytest.approx(0.2)


@pytest.fixture
def english():
    from hepmate import i18n
    old = i18n.get_language()
    i18n.set_language("en")
    yield
    i18n.set_language(old)


def test_unsupported_structures(english):
    """What the translation cannot do stops with a message that says why."""
    m = load_model(ZEEBABU)
    m.fields["h"].reps["SU2L"] = "2"                              # a doublet scalar with L L: three doublets
    with pytest.raises(mt.Unsupported, match="f_ZB: odd number of doublets"):
        mt.render_model(m)
    m = load_model(ZEEBABU)
    f = next(t for t in m.declared if t["coupling"] == "f_ZB")
    f["fields"] = [("Q", False), ("Q", False), ("h", False)]      # two quarks: color with epsilon
    with pytest.raises(mt.Unsupported, match="f_ZB: color contracted only as triplet times antitriplet"):
        mt.render_model(m)
    m = load_model(ZEEBABU)
    g = next(t for t in m.declared if t["coupling"] == "g_ZB")
    g["fields"] = [("ec", True), ("ec", False), ("k", True)]      # a conjugated fermion
    with pytest.raises(mt.Unsupported, match="g_ZB: only Yukawas of two \\(left-handed\\) fermions"):
        mt.render_model(m)
    m = load_model(LQ)
    m.fields["S1"].reps["SU3c"] = "8"                             # a color octet
    with pytest.raises(mt.Unsupported, match="S1: only color singlets, triplets and antitriplets"):
        mt.render_model(m)


def test_leptoquark_model_file():
    """The scalar leptoquark S1 ~ (3b, 1, 1/3), declared with Bar@SU3c[fund] and written as in Matchete's S1S3LQs
    model: Q L S1 = S1[a] eps Bar[CConj[q[a]]] l, and uc ec S1* through its hermitian conjugate, S1[a] Bar[CConj[u[a]]] e
    with the coupling conjugated."""
    text = mt.render_model(load_model(LQ))
    assert "DefineField[S1, Scalar, Indices->{Bar@SU3c[fund]}, Charges->{U1Y[1/3]}, Mass->{Heavy, MS1}];" in text
    assert ("PlusHc[(-1) lambdaL[p5x0,p5x1] Bar@CG[eps[SU2L],{i5x0,i5x1}] S1[c0x5] "
            "Bar@CConj[q[c0x5,i5x0,p5x0]]**l[i5x1,p5x1]]") in text
    assert "PlusHc[(-1) Bar@lambdaR[p6x0,p6x1] S1[c0x6] Bar@CConj[u[c0x6,p6x0]]**e[p6x1]]" in text
    # |S1|^4 and the Higgs portal: each antitriplet with its triplet, in the order of the fields
    assert "(1/2) lambdaS1[] Bar@S1[c0x4] S1[c0x4] Bar@S1[c2x4] S1[c2x4]" in text
    assert "(1) lambdaHS1[] Bar@H[i3x0] H[i3x0] Bar@S1[c2x3] S1[c2x3]" in text
    assert "FreeLag[S1]" in text and "Yu" not in text
    vals, scale = mt.point(load_model(LQ))
    assert vals["MS1"] == pytest.approx((3.997e6) ** 0.5) and scale == 2000
    assert mt.missing_values(load_model(LQ), vals) == []


def test_vector_like_lepton_model_file():
    """A vector-like pair E, Ec is one Dirac field (as Matchete's E_VLL model): Ec L H* = Bar[E] PL l H^dagger; the
    Dirac mass term is in FreeLag, the mass mixing m_Ee ec E is left out and must be zero."""
    m = load_model(VLL)
    text = mt.render_model(m)
    assert "DefineField[Eh, Fermion, Indices->{}, Charges->{U1Y[-1]}, Mass->{Heavy, MEh}];" in text
    assert "PlusHc[(1) yE[p3x1] Bar@H[i3x1] Bar@Eh[]**PL**l[i3x1,p3x1]]" in text
    assert "mEe" not in text and "FreeLag[Eh]" in text
    vals, _ = mt.point(m)
    assert vals["MEh"] == pytest.approx(1000) and vals["yE"] == [0, 0.05, 0]
    assert mt.names(m)["Ec"] == "Eh"
    # a negative (or complex) Dirac mass: its phase goes into Ec, so into the couplings of Ec
    from hepmate import params as pm
    v = pm.set_value(m, pm.read(m), "M_E", -1000)
    vals, _ = mt.point(m, values=v)
    assert vals["MEh"] == pytest.approx(1000)
    assert np.allclose(np.array(vals["yE"], dtype=complex), [0, -0.05, 0])
    v = pm.set_value(m, pm.read(m), "m_Ee[2]", 1.0)
    with pytest.raises(ValueError, match="m_Ee"):
        mt.point(m, values=v)


def _vl_doublet_model(terms, mass=("D", "Dc"), factor="1"):
    """The SM plus a vector-like doublet pair D, Dc, a second one F, Fc, a heavy Majorana singlet and heavy scalars."""
    import yaml
    from hepmate.spec import model_from_dict
    d = yaml.safe_load(VLL.read_text(encoding="utf-8"))
    d["fields"] = [f for f in d["fields"] if f["name"] not in ("E", "Ec")]
    for n, y, comps in (("D", "-3/2", "{Dm, Dmm}"), ("Dc", "3/2", "{Dcpp, Dcp}"),
                        ("F", "-1/2", "{Fn, Fm}"), ("Fc", "1/2", "{Fcp, Fcn}")):
        d["fields"].append({"name": n, "spin": "1/2", "gen": 1, "rep": {"SU2L": "2"}, "charge": {"U1Y": y},
                            "sarah": {"name": n, "components": comps}})
    d["fields"] += [{"name": "N", "spin": "1/2", "gen": 1, "sarah": {"name": "n", "components": "conj[nR]"}},
                    {"name": "S", "spin": 0, "charge": {"U1Y": 1}, "sarah": {"name": "S", "components": "Sp"}},
                    {"name": "Phi", "spin": 0, "rep": {"SU2L": "2"}, "charge": {"U1Y": "3/2"},
                     "sarah": {"name": "Phi", "components": "{Ppp, Pp}"}}]
    d["lagrangian"] = [t for t in d["lagrangian"] if t["coupling"] not in ("M_E", "y_E", "m_Ee")]
    d["lagrangian"] += [{"coupling": "M_D", "fields": list(mass), "factor": factor}, {"coupling": "M_F", "fields": ["F", "Fc"]},
                        {"coupling": "M_N", "fields": ["N", "N"], "factor": "1/2"},
                        {"coupling": "m_S2", "fields": ["S*", "S"]}, {"coupling": "m_P2", "fields": ["Phi*", "Phi"]}]
    d["lagrangian"] += [{"coupling": f"k{i}", "fields": list(t)} for i, t in enumerate(terms)]
    d["parameters"] = {"lambda_H": 0.26}
    return model_from_dict(d)


def _value(expr, values, dirac):
    """Numerical value of a translated term with real numbers for the SU(2) components (flavor and spinors left out):
    ``values`` = {Weyl field: components}, ``dirac`` = {Matchete name: (left-handed part, conjugate of the right one)}."""
    import itertools
    import re
    eps = np.array([[0, 1], [-1, 0]])
    total, idx = 0.0, sorted(set(re.findall(r"i\d+x\d+", expr)))
    left, right = expr.split("**")[0], expr.split("**")[-1]
    for combo in itertools.product((0, 1), repeat=len(idx)):
        at, x = dict(zip(idx, combo)), -1.0 if "(-1)" in expr else 1.0
        for a, b in re.findall(r"CG\[eps\[SU2L\],\{(\w+),(\w+)\}\]", expr):
            x *= eps[at[a], at[b]]
        body = re.sub(r"(Bar@)?CG\[eps\[SU2L\],\{\w+,\w+\}\]", "", expr).replace("(-1)", "")
        for bar, cc, name, args in re.findall(r"(Bar@)?(CConj\[)?(\w+)\[([\w,]*)\]", body):
            i = next((at[k] for k in args.split(",") if k in at), 0)
            if name in dirac:
                dagger = "**PR**" in expr
                # Bar[Psi] PL is the conjugate of the right-handed part; in a term given as its hermitian conjugate
                # both fermions are right-handed parts
                x *= dirac[name][1 if dagger or (bar and not cc) else 0][i]
            else:
                x *= values[name][i]
        total += x
    return total


@pytest.mark.parametrize("mass", [("D", "Dc"), ("Dc", "D")])
@pytest.mark.parametrize("term", [("L", "Dc", "S*"), ("Dc", "L", "S*"), ("ec", "D", "H"), ("ec", "Dc", "Phi*"),
                                  ("ec", "Phi", "Dc"), ("N", "Dc", "Phi*"), ("Phi*", "N", "Dc"), ("Dc", "N", "Phi"),
                                  ("Dc", "Fc", "S"), ("Fc", "Dc", "S"), ("D", "Fc", "S"), ("L", "D", "S")])
def test_vector_like_doublets_have_the_contraction_of_the_yaml(term, mass):
    """The conjugate of the right-handed part of Matchete's doublet is eps Dc: a term with Dc loses (or gets) an epsilon.
    Written with the epsilon of the YAML, Matchete stopped with UncontractedIndices::nonconj (23 Dec 2026)."""
    from fractions import Fraction
    m = _vl_doublet_model([term], mass)
    info = mt._prepare(m)
    k = next(i for i, t in enumerate(m.declared) if t["coupling"] == "k0")
    expr, _, _, _ = mt._term(m, info, m.declared[k], k)
    rng = np.random.default_rng(3)
    v = {n: rng.normal(size=2 if f.reps.get("SU2L", "1") == "2" else 1) for n, f in m.fields.items()}
    eps = np.array([[0, 1], [-1, 0]])
    # the Dirac mass Psibar Psi fixes the conjugate of the right-handed part from the mass term of the YAML
    main = {n: i for n, i in info.items() if i.get("partner")}
    dirac = {}
    for n, i in main.items():
        first = m.declared[i["mass_term"]]["fields"][0][0]
        right = eps @ v[i["partner"]] if first == n else v[i["partner"]] @ eps
        assert right @ v[n] == pytest.approx(v[first] @ eps @ v[n if first != n else i["partner"]])
        dirac[i["sym"]] = (v[n], right)
    dirac["Nh" if "Nh" in expr else "N"] = (v["N"], v["N"])
    values = {"l": v["L"], "e": v["ec"], "H": v["H"], info["S"]["sym"]: v["S"], info["Phi"]["sym"]: v["Phi"]}
    dbl = [(n.rstrip("*"), n.endswith("*")) for n in term if m.fields[n.rstrip("*")].reps.get("SU2L", "1") == "2"]
    (a, ca), (b, cb) = dbl
    want = v[a] @ (np.eye(2) if ca != cb else eps) @ v[b] * np.prod([v[n.rstrip("*")][0] for n in term
                                                                    if n.rstrip("*") not in (a, b)])
    assert _value(expr, values, dirac) == pytest.approx(want)
    assert all(i["y"] == Fraction(m.fields[n].charges["U1Y"]) for n, i in main.items())


def test_vector_like_doublet_model_file():
    text = mt.render_model(_vl_doublet_model([("L", "Dc", "S*"), ("ec", "D", "H")]))
    assert "DefineField[D" in text and "Indices->{SU2L[fund]}, Charges->{U1Y[-3/2]}" in text
    line = next(x for x in text.splitlines() if " k0[" in x)
    assert "eps" not in line and "**PL**l[" in line and "(-1)" not in line
    assert "eps[SU2L]" in next(x for x in text.splitlines() if " k1[" in x)


def test_ec_l_with_a_new_doublet():
    """Rc L with a heavy scalar and SM fermions only: Bar[e] l, without projector (chiral fields), as in Matchete's SM."""
    import yaml
    from hepmate.spec import model_from_dict
    d = yaml.safe_load(VLL.read_text(encoding="utf-8"))
    d["fields"] = [f for f in d["fields"] if f["name"] not in ("E", "Ec")]
    d["fields"].append({"name": "Phi", "spin": 0, "rep": {"SU2L": "2"}, "charge": {"U1Y": "1/2"},
                        "sarah": {"name": "Phi", "components": "{Php, Ph0}"}})
    d["lagrangian"] = [t for t in d["lagrangian"] if t["coupling"] not in ("M_E", "y_E", "m_Ee")]
    d["lagrangian"] += [{"coupling": "mu_Phi2", "fields": ["Phi*", "Phi"]},
                        {"coupling": "y_Phi", "fields": ["ec", "L", "Phi*"]}]
    d["parameters"] = {"lambda_H": 0.26, "mu_Phi2": 4.0e6, "y_Phi": [[0.1, 0, 0], [0, 0, 0], [0, 0, 0]]}
    text = mt.render_model(model_from_dict(d))
    assert "PlusHc[(1) yPhi[p6x0,p6x1] Bar@Phi[i6x1] Bar@e[p6x0]**l[i6x1,p6x1]]" in text


def test_ma_formula_leading_order():
    """The v^2 expansion used for the check agrees with the exact one-loop formula."""
    vals, _ = mt.point(load_model(SCOTO))
    lam5, v = 1e-3, mt.V_EW
    P = mt.scotogenic_weinberg(lam5, vals["yN"], vals["MNh"], vals["Meta"])
    y = np.array(vals["yN"])
    mR, mI = vals["Meta"] ** 2 + lam5 * v ** 2 / 2, vals["Meta"] ** 2 - lam5 * v ** 2 / 2
    f = lambda x, a: x / (x - a) * np.log(x / a)
    E = sum(np.outer(y[k], y[k]) * M / (32 * np.pi ** 2) * (f(mR, M ** 2) - f(mI, M ** 2))
            for k, M in enumerate(vals["MNh"]))
    assert np.max(abs(E - P)) / np.max(abs(E)) < 1e-6


def test_script_and_parse():
    vals, scale = mt.point(load_model(SCOTO))
    s = mt.script_text("/x/Matchete", "/r/m.m", "/r", 5, 1, vals, scale)
    assert "Matchete`$TerminalMonitorEnabled = False;" in s
    assert "EFTOrder -> 5" in s and "ShiftRenCouplings -> True" in s
    assert '"MNh" -> {1000, 2000, 3000}' in s
    assert "\\[Mu]bar2" in s and s.strip().endswith("Quit[];")
    out = mt.parse_output("HEPMATE_BEGIN 10\nHEPMATE_STARTED 12\nHEPMATE_STAGE match 12\n"
                          "HEPMATE_STAGE map 40\nHEPMATE_RULES 3\nHEPMATE_STAGE numeric 41\n"
                          "MCVAL Coupling[cllHH, {1, 2}, 0] := -1.5*^-16 + 2.*^-18*I\n"
                          "MCVAL Coupling[cHl1, {1, 1}, 0] := 0.3*gY^2\n"
                          "HEPMATE_FINISHED 42\n")
    assert out["finished"] and out["rules"] == 3 and out["marks"]["map"] == 40
    assert out["values"][("cllHH", (1, 2))] == pytest.approx(-1.5e-16 + 2e-18j)
    assert ("cHl1", (1, 1)) in out["symbolic"]


FAKE = r'''#!/usr/bin/env python3
import sys, os, re
script = open(sys.argv[2]).read()
d = re.search(r'SetDirectory\["([^"]+)"\]', script).group(1)
assert os.path.isfile(os.path.join(d, "Kernel", "init.m")), "Matchete not found"
model = re.search(r'LoadModel\["([^"]+)"\]', script).group(1)
assert 'ParentModel["SM"]' in open(model).read()
out = re.search(r'Put\[nz, "([^"]+)"\]', script).group(1)
pdir = re.search(r'mcDir = "([^"]+)"', script).group(1)
os.makedirs(pdir, exist_ok=True)
here = os.path.dirname(os.path.abspath(__file__))
oom = os.path.exists(os.path.join(here, "oom"))
piecefail = os.path.exists(os.path.join(here, "piecefail"))      # the 2nd piece fails as Zee-Babu's did
assert "CheckAbort" in script and "HEPMATE_PIECEFAIL" in script and "HEPMATE_WHOLE" in script
whole_asked = 'Print["HEPMATE_WHOLE asked"]' in script
fwhole = os.path.join(pdir, "whole-l1.m")
def whole(why):
    old = os.path.exists(fwhole)
    print("HEPMATE_WHOLE " + why)
    open(fwhole, "w").write("0\n")
    print(f"HEPMATE_PIECE 1 1 whole-l1 9 1.50 {int(old)}")
print("HEPMATE_BEGIN 100"); print("HEPMATE_STARTED 105")
print("HEPMATE_STAGE match 105")
if whole_asked:
    whole("asked")
elif os.path.exists(fwhole):
    whole("saved")
else:
    print("HEPMATE_PIECES 3")
    for k, name in enumerate(["tree", "log-hScalar", "pow-hScalar-lFermion"], 1):
        f = os.path.join(pdir, name + ".m")
        old = os.path.exists(f)
        if oom and k == 3:
            print("HEPMATE_OUTOFMEMORY " + name + " 7.50"); sys.exit(0)
        if piecefail and k == 2:
            print("Complement::heads: Heads List and Missing at positions 2 and 1 are expected to be the same.")
            print(f"HEPMATE_PIECEFAIL {k} 3 {name}")
            whole(name)
            break
        open(f, "w").write("0\n")
        print(f"HEPMATE_PIECE {k} 3 {name} 4 1.25 {int(old)}")
open(out, "w").write("{}\n")
print("HEPMATE_STAGE map 130")
print("HEPMATE_RULES 7"); print("HEPMATE_STAGE numeric 131")
for line in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cll.txt")):
    print(line.rstrip())
print("MCVAL Coupling[cHl1, {1, 1}, 0] := 0.1*Coupling[gY, {}, 0]^2")
print("MCVAL Coupling[cHl3, {1, 1}, 0] := 1.2*^-10")
print("MCVAL Coupling[cH4, {}, 0] := 0.001")
print("HEPMATE_FINISHED 133 2.50")
'''


def _mma(c):
    return f"{c.real:.15e}".replace("e", "*^") + " + " + f"{c.imag:.15e}".replace("e", "*^") + "*I"


@pytest.fixture
def setup(tmp_path):
    codes = tmp_path / "codes"
    sarah, spheno, mat = codes / "SARAH", codes / "SPheno", codes / "Matchete"
    (sarah / "Models").mkdir(parents=True)
    spheno.mkdir()
    (mat / "Kernel").mkdir(parents=True)
    (mat / "Models").mkdir()
    (mat / "Kernel" / "init.m").write_text("(* fake *)\n", encoding="utf-8")
    (mat / "Models" / "SMEFT_Warsaw.m").write_text("(* fake *)\n", encoding="utf-8")
    (mat / "version").write_text("0.6.1\n", encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    ws_ = fake_program(bindir / "wolframscript", FAKE)
    ws = tmp_path / "ws"
    init_workspace(ws, sarah, spheno, wolframscript=str(ws_))
    return {"ws": ws, "mat": mat, "bin": bindir}


def _cli(args, cwd):
    env = dict(os.environ, PYTHONPATH=str(REPO))
    return subprocess.run([sys.executable, "-m", "hepmate"] + args, cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8")


def _write_cll(bindir, factor=1.0):
    vals, _ = mt.point(load_model(SCOTO))
    P = mt.scotogenic_weinberg(vals["lambda5"], vals["yN"], vals["MNh"], vals["Meta"])
    C = -factor * P / mt.V_EW ** 2
    (bindir / "cll.txt").write_text("".join(f"MCVAL Coupling[cllHH, {{{i + 1}, {j + 1}}}, 0] := {_mma(C[i, j])}\n"
                                            for i in range(3) for j in range(3)), encoding="utf-8")


def test_eft_cli(setup):
    r = _cli(["init", str(setup["ws"]), "--matchete-src", str(setup["mat"])], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Matchete 0.6.1" in r.stdout
    assert load_workspace(setup["ws"]).matchete == (setup["ws"] / "tools" / "Matchete").resolve()
    _write_cll(setup["bin"])
    r = _cli(["matchete", str(SCOTO), "--order", "5"], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "cociente de valores singulares: 1.0000, 1.0000, 1.0000  ✓" in r.stdout
    assert "9 de dim. 5, 1 de dim. 6, 1 desplazamientos" in r.stdout and "cHl3" in r.stdout
    res = setup["ws"] / "results" / "ScotogenicHM" / "matchete"
    s = json.loads((res / "summary.json").read_text(encoding="utf-8"))
    assert s["check"]["ok"] and abs(s["check"]["c"][0] - 1) < 1e-9
    assert (res / "ScotogenicHM_Matchete.m").is_file() and (res / "matching.m").is_file()
    # a wrong normalization is caught
    _write_cll(setup["bin"], factor=2.0)
    r = _cli(["matchete", str(SCOTO), "--order", "5"], setup["ws"])
    assert r.returncode == 1 and "2.0000" in r.stdout and "✗" in r.stdout


def test_eft_without_matchete(setup):
    r = _cli(["matchete", str(SCOTO)], setup["ws"])
    assert r.returncode == 2 and "--matchete-src" in r.stdout + r.stderr


def test_only_model_zeebabu_and_unsupported(setup):
    r = _cli(["init", str(setup["ws"]), "--matchete-src", str(setup["mat"])], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    r = _cli(["--lang", "en", "matchete", str(ZEEBABU), "--only-model"], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    text = (setup["ws"] / "results" / "ZeeBabuHM" / "matchete" / "ZeeBabuHM_Matchete.m").read_text(encoding="utf-8")
    assert "Bar@CConj[l[" in text and "Bar@CConj[e[" in text
    # a model the translation does not take still stops with return code 2 and says why
    bad = setup["ws"] / "models" / "bad.yaml"
    bad.parent.mkdir(exist_ok=True)
    bad.write_text(ZEEBABU.read_text(encoding="utf-8").replace('fields: ["L", "L", "h"]', 'fields: ["Q", "Q", "h"]'),
                   encoding="utf-8")
    r = _cli(["--lang", "en", "matchete", str(bad), "--only-model"], setup["ws"])
    assert r.returncode == 2
    assert ("Cannot translate this model to Matchete: f_ZB: color contracted only as triplet times antitriplet "
            "in the translation to Matchete") in r.stdout + r.stderr


def test_whole_matching_when_a_piece_fails(setup):
    """A one-loop piece that fails (Missing[...] or an abort, as Zee-Babu's log-type trace with Matchete 0.6.1) makes
    the kernel do the whole matching with Matchete's own Match; it is saved and reused; --whole asks for it."""
    _cli(["init", str(setup["ws"]), "--matchete-src", str(setup["mat"])], setup["ws"])
    _write_cll(setup["bin"])
    (setup["bin"] / "piecefail").write_text("", encoding="utf-8")
    r = _cli(["--lang", "en", "matchete", str(SCOTO), "--order", "5"], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "The trace-by-trace matching failed in log-hScalar" in r.stdout
    assert "Matchete's Match in one piece" in r.stdout
    res = setup["ws"] / "results" / "ScotogenicHM" / "matchete"
    s = json.loads((res / "summary.json").read_text(encoding="utf-8"))
    assert s["matching_mode"] == "whole" and s["piece_failed"] == "log-hScalar" and s["check"]["ok"]
    pdirs = list(res.glob("pieces_d5_l1_*"))
    assert len(pdirs) == 1 and (pdirs[0] / "whole-l1.m").is_file() and not (pdirs[0] / "log-hScalar.m").exists()
    # the next run reuses the saved whole matching (no piecewise attempt)
    (setup["bin"] / "piecefail").unlink()
    r = _cli(["--lang", "en", "matchete", str(SCOTO), "--order", "5"], setup["ws"])
    assert r.returncode == 0 and "failed in" not in r.stdout and "Matchete's Match in one piece" in r.stdout
    s = json.loads((res / "summary.json").read_text(encoding="utf-8"))
    assert s["matching_mode"] == "whole" and s["piece_failed"] is None
    # --whole from the start, with fresh traces
    r = _cli(["--lang", "en", "matchete", str(SCOTO), "--order", "5", "--whole", "--restart"], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Matchete's Match in one piece" in r.stdout


def test_script_falls_back_to_whole_match():
    vals, scale = mt.point(load_model(SCOTO))
    txt = mt.script_text("/x/Matchete", "/r/m.m", "/r", 6, 1, vals, scale)
    # one-loop pieces are checked (abort or Missing[...]) and the whole Match is the fallback, also reused when saved
    assert txt.count("mcPieceC[\"log-") == 1 and txt.count("mcPieceC[\"pow-") == 1
    assert "CheckAbort[MemoryConstrained[expr, mcCap, $Aborted], $Failed]" in txt
    assert '!FreeQ[r, _Missing | $Failed]' in txt
    assert 'If[mcBad =!= "", Print["HEPMATE_WHOLE ", mcBad];' in txt
    assert 'LEFT = mcPiece["whole-l1", 1, 1, Match[LUV, LoopOrder -> 1, EFTOrder -> 6]]' in txt
    assert 'If[FileExistsQ[FileNameJoin[{mcDir, "whole-l1.m"}]], mcBad = "saved"];' in txt
    whole = mt.script_text("/x/Matchete", "/r/m.m", "/r", 6, 1, vals, scale, whole=True)
    assert 'Print["HEPMATE_WHOLE asked"];' in whole and "mcLT" not in whole and "ListPowerTypeTraces" not in whole
    tree = mt.script_text("/x/Matchete", "/r/m.m", "/r", 6, 0, vals, scale, whole=True)
    assert "HEPMATE_WHOLE" not in tree.split("HEPMATE_STAGE match")[1]
    srv = mt.server_script_text("/x/Matchete", "/r/m.m", "/r", "/r/session", 6, 1, whole=True)
    assert 'Print["HEPMATE_WHOLE asked"];' in srv
    r = mt.parse_output("HEPMATE_PIECES 33\nHEPMATE_PIECE 1 33 tree 0 0.19 0\n"
                        "HEPMATE_PIECEFAIL 2 33 log-hScalar\nHEPMATE_WHOLE log-hScalar\n"
                        "HEPMATE_PIECE 1 1 whole-l1 9 1.50 0\n")
    assert r["piece_failed"] == "log-hScalar" and r["whole"] == "log-hScalar"


def test_eft_resume_and_memory(setup):
    _cli(["init", str(setup["ws"]), "--matchete-src", str(setup["mat"])], setup["ws"])
    _write_cll(setup["bin"])
    (setup["bin"] / "oom").write_text("", encoding="utf-8")
    r = _cli(["matchete", str(SCOTO), "--max-memory", "8"], setup["ws"])
    assert r.returncode == 1
    assert "memoria máx. 8.0 GB" in r.stdout
    assert "límite de memoria (7.5 GB) en: pow-hScalar-lFermion" in r.stdout and "continúa" in r.stdout
    (setup["bin"] / "oom").unlink()
    r = _cli(["matchete", str(SCOTO), "--max-memory", "8"], setup["ws"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Se reutilizan 2 trazas" in r.stdout
    assert "3/3 trazas (2 reutilizadas)" in r.stdout and "memoria máx. 2.5 GB" in r.stdout
    r = _cli(["matchete", str(SCOTO), "--max-memory", "8", "--restart"], setup["ws"])
    assert r.returncode == 0 and "apartadas" in r.stdout and "reutilizadas" not in r.stdout


# ----------------------------------------------------------------------------
# Persistent kernel
# ----------------------------------------------------------------------------
def test_server_script_and_shared_numerics():
    vals, scale = mt.point(load_model(SCOTO))
    one = mt.script_text("/x/Matchete", "/r/m.m", "/r", 5, 1, vals, scale)
    srv = mt.server_script_text("/x/Matchete", "/r/m.m", "/r", "/r/session", 5, 1)
    # the same symbolic matching and the same evaluation function in both
    for frag in ('Get["Kernel/init.m"];', "EFTOrder -> 5", "mcEvalPoint[vals_Association, scale_?NumericQ]",
                 "mcNum[e_] := Module", "NumericReplacementsSM", "MapEffectiveCouplings"):
        assert frag in one and frag in srv
    assert 'mcEvalPoint[<|"MNh" -> {1000, 2000, 3000}' in one and one.strip().endswith("Quit[];")
    # the server has no point of its own: it waits for requests until told to stop
    assert "mcVals = <|" not in srv and 'FileNames["*.req"' in srv and "mcServe[];" in srv
    assert f'mcQuit = "{Path("/r/session/quit").resolve().as_posix()}"' in srv and "HEPMATE_READY" in srv
    assert srv.index("$HistoryLength = 0;") < srv.index("SetDirectory")


SERVER = r'''#!{py}
import os, re, sys, time
script = open(sys.argv[2]).read()
q = lambda k: re.search(k + r' = "([^"]+)"', script).group(1)
req, res, quit_, alive = q("mcReqDir"), q("mcResDir"), q("mcQuit"), q("mcAlive")
if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "die_at_start")):
    print("HEPMATE_OUTOFMEMORY X-terms 7.50"); sys.exit(0)
print("HEPMATE_BEGIN 100"); print("HEPMATE_STARTED 105"); print("HEPMATE_STAGE match 105")
print("HEPMATE_PIECES 1"); print("HEPMATE_PIECE 1 1 tree 4 1.25 0")
print("HEPMATE_STAGE map 130"); print("HEPMATE_RULES 7")
print("HEPMATE_READY 131 1.50", flush=True)
n = 0
while not os.path.exists(quit_):
    fs = sorted(f for f in os.listdir(req) if f.endswith(".req"))
    if not fs:
        time.sleep(0.02); continue
    txt = open(os.path.join(req, fs[0])).read(); os.remove(os.path.join(req, fs[0]))
    n += 1
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "die_at_point")):
        sys.exit(3)
    num = lambda k: float(re.search(r'"%s" -> ([^,|]+)' % k, txt).group(1).replace("*^", "e"))
    scale, lam = num("scale"), num("lambda5")
    out = ["HEPMATE_STAGE numeric 140",
           "MCVAL Coupling[cllHH, {1, 2}, 0] := %.6e" % (lam * scale),
           "MCVAL Coupling[cHl1, {1, 1}, 0] := 0.1*Coupling[gY, {}, 0]^2",
           "HEPMATE_FINISHED 141 %.2f" % (1.5 + 0.1 * n)]
    for k in (1, 2, 3):
        print("HEPMATE_COEF %d 3 c%d" % (k, k), flush=True)
    out_f = os.path.join(res, fs[0][:-4] + ".res")
    open(out_f + ".tmp", "w").write("\n".join(out) + "\n"); os.rename(out_f + ".tmp", out_f)
    print("HEPMATE_DONE " + fs[0][:-4], flush=True)
print("HEPMATE_QUIT")
'''


def _server(tmp_path):
    (tmp_path / "bin").mkdir(exist_ok=True)
    srv = fake_program(tmp_path / "bin" / "wolframscript", SERVER.replace("{py}", sys.executable))
    sd = tmp_path / "session"
    script = tmp_path / "server.wls"
    script.write_text(mt.server_script_text("/x/Matchete", "/r/m.m", tmp_path / "out", sd, 5, 1), encoding="utf-8")
    (tmp_path / "out").mkdir(exist_ok=True)
    return srv, script, sd


def test_session_evaluates_several_points_in_one_kernel(tmp_path):
    srv, script, sd = _server(tmp_path)
    with mt.Session(str(srv), script, tmp_path / "out", sd, heartbeat=0.05) as s:
        pid = s.proc.pid
        a = s.evaluate({"lambda5": 1e-9}, 5000.0)
        b = s.evaluate({"lambda5": 2e-9}, 1000.0)
        assert s.proc.pid == pid and s.starts == 1                 # the same kernel
        # the start-up information (matching) is part of every result, as in a single run
        for r in (a, b):
            assert r["finished"] and r["rules"] == 7 and r["pieces"] == 1 and r["done_pieces"] == 1
            assert r["marks"]["map"] == 130
        assert a["values"][("cllHH", (1, 2))] == pytest.approx(5e-6)
        assert b["values"][("cllHH", (1, 2))] == pytest.approx(2e-6)       # the point and the scale arrive
        assert ("cHl1", (1, 1)) in a["symbolic"]
        assert a["memory_gb"] == pytest.approx(1.6) and b["memory_gb"] == pytest.approx(1.7)   # leak monitor
        assert a["request"] != b["request"] and b["kernel_points"] == 2
        # the heartbeat keeps touching the file the kernel watches
        m0 = (sd / "alive").stat().st_mtime
        import time as _t
        _t.sleep(0.3)
        assert (sd / "alive").stat().st_mtime > m0
    assert s.proc is None and "HEPMATE_QUIT" in (tmp_path / "out" / "matchete.log").read_text(encoding="utf-8")


def test_session_progress_of_a_point_ends_before_it_returns(tmp_path):
    """The reader thread runs behind the result file; evaluate waits for it, so the progress of
    one point never shows up after the next point has started."""
    import time as _t
    srv, script, sd = _server(tmp_path)
    seen = []

    def slow(f):
        _t.sleep(0.05)
        seen.append(f[1])
    with mt.Session(str(srv), script, tmp_path / "out", sd, progress=slow) as s:
        s.evaluate({"lambda5": 1e-9}, 1000.0)
        assert seen[-3:] == ["1", "2", "3"]
        seen.clear()
        s.evaluate({"lambda5": 2e-9}, 1000.0)
        assert seen == ["1", "2", "3"]


def test_session_recycles_the_kernel(tmp_path):
    srv, script, sd = _server(tmp_path)
    with mt.Session(str(srv), script, tmp_path / "out", sd, recycle_after=2) as s:
        pids = []
        for k in range(5):
            r = s.evaluate({"lambda5": 1e-9 * (k + 1)}, 1000.0)
            pids.append(s.proc.pid)
            assert r["values"][("cllHH", (1, 2))] == pytest.approx(1e-6 * (k + 1))
        assert s.starts == 3 and len(set(pids)) == 3 and pids[0] == pids[1] and pids[2] == pids[3]


def test_session_failures(tmp_path):
    srv, script, sd = _server(tmp_path)
    (srv.parent / "die_at_start").write_text("", encoding="utf-8")
    with pytest.raises(mt.SessionError) as e:
        mt.Session(str(srv), script, tmp_path / "out", sd).start()
    assert e.value.result["oom"] == "X-terms" and not e.value.result["finished"]
    (srv.parent / "die_at_start").unlink()
    (srv.parent / "die_at_point").write_text("", encoding="utf-8")
    s = mt.Session(str(srv), script, tmp_path / "out", sd).start()
    with pytest.raises(mt.SessionError) as e:
        s.evaluate({"lambda5": 1e-9}, 1000.0)
    assert e.value.result["returncode"] == 3
    s.close()
    (srv.parent / "die_at_point").unlink()
    with pytest.raises(RuntimeError, match="no/such"):
        mt.Session("/no/such/wolframscript", script, tmp_path / "out", sd).start()


def test_eft_cli_points_in_one_kernel(setup):
    _cli(["init", str(setup["ws"]), "--matchete-src", str(setup["mat"])], setup["ws"])
    wl = setup["bin"] / "wolframscript"
    wl.write_text(SERVER.replace("{py}", sys.executable), encoding="utf-8")          # the kernel that stays open
    r = _cli(["matchete", str(SCOTO), "--points", "base,tev,base", "--order", "5"], setup["ws"])
    assert r.returncode in (0, 1), r.stdout + r.stderr      # 1: the fake's numbers do not pass matchete.check
    res = setup["ws"] / "results" / "ScotogenicHM"
    sb = json.loads((res / "matchete_base" / "summary.json").read_text(encoding="utf-8"))
    st = json.loads((res / "matchete_tev" / "summary.json").read_text(encoding="utf-8"))
    assert sb["point_name"] == "base" and st["point_name"] == "tev"
    assert sb["coefficients"]["cllHH[1, 2]"] != st["coefficients"]["cllHH[1, 2]"]       # each point its own values
    assert Path(sb["matching_file"]).parts[-2:] == ("matchete_session", "matching.m")
    log = (res / "matchete_session" / "matchete.log").read_text(encoding="utf-8")
    assert log.count("HEPMATE_READY") == 1 and log.count("HEPMATE_QUIT") == 1       # one kernel for all
    assert (res / "matchete_session" / "run_matchete_server.wls").is_file()
    # errors: --points with --point, and an unknown name
    r = _cli(["matchete", str(SCOTO), "--points", "tev", "--point", "tev"], setup["ws"])
    assert r.returncode == 2
    r = _cli(["matchete", str(SCOTO), "--points", "nope"], setup["ws"])
    assert r.returncode == 2 and "nope" in r.stdout + r.stderr
    # a kernel that dies while starting is reported like a single run
    (setup["bin"] / "die_at_start").write_text("", encoding="utf-8")
    r = _cli(["matchete", str(SCOTO), "--points", "tev"], setup["ws"])
    assert r.returncode == 1 and "X-terms" in r.stdout


def test_session_starts_a_new_kernel_after_one_died(tmp_path):
    """A kernel that dies at one point fails that point only: the next point starts a new kernel (at most
    max_restarts times), instead of failing every point after it (2 Dec 2026, a profile of the Scotogenic model)."""
    srv, script, sd = _server(tmp_path)
    s = mt.Session(str(srv), script, tmp_path / "out", sd).start()
    try:
        (srv.parent / "die_at_point").write_text("", encoding="utf-8")
        with pytest.raises(mt.SessionError):
            s.evaluate({"lambda5": 1e-9}, 1000.0)
        (srv.parent / "die_at_point").unlink()
        r = s.evaluate({"lambda5": 2e-9}, 1000.0)
        assert r["values"][("cllHH", (1, 2))] == pytest.approx(2e-6)
        assert s.restarts == 1 and s.starts == 2
        # a kernel that keeps dying: after max_restarts the points fail without new starts
        s.max_restarts = 2
        (srv.parent / "die_at_point").write_text("", encoding="utf-8")
        for _ in range(3):
            with pytest.raises(mt.SessionError):
                s.evaluate({"lambda5": 1e-9}, 1000.0)
        assert s.restarts == 2 and s.starts == 3
    finally:
        s.close(kill=True)


def test_sm_higgs_parameters_get_numbers():
    """Matchete's NumericReplacementsSM names the Higgs parameters as in the EFT (cH2, cH4); the UV model has those of
    Matchete's SM (mu2, lambda), which stayed symbolic, so C_Hl1 of a vector-like lepton never reached DsixTools
    (12 Dec 2026). The script maps them, with the same normalization."""
    text = mt.script_text("/m", "/m/x.m", "/o", values={}, scale=1000.0)
    # Matchete writes it Coupling[mu2, {}, 2] (third argument: the order of the power counting)
    assert 'Coupling[s_Symbol /; SymbolName[s] === "\\[Mu]2", {}, ___] :> Evaluate[mcPar[[1]]^2]' in text
    assert 'Coupling[s_Symbol /; SymbolName[s] === "\\[Lambda]", {}, ___] :> Evaluate[mcPar[[2]]]' in text
    assert 'KeyExistsQ[mcSMH, SymbolName[s]]' in text
    assert 'mcSMp = Names["*`ParametersSM"]' in text
    assert text.index("HEPMATE_NOSM") < text.index("HEPMATE_SMHIGGS") < text.index("mcFl = (# /. mcSM)")
