"""The likelihood: user data (theory errors, CL limits, curves, derived observables), smelli part, replacements
of smelli observables, levels in sigmas, and the neutrino observables of the Weinberg coefficient."""
import math

import numpy as np
import pytest

from hepmate import likelihood as lk


# ------------------------------------------------------------------ terms of the user's data
def test_cl_limit_is_a_half_normal_likelihood():
    assert lk.z_of_cl(0.90) == pytest.approx(1.6449, abs=1e-4) and lk.z_of_cl(0.95) == pytest.approx(1.9600, abs=1e-4)
    d = lk.parse_data([{"observable": "b", "upper": 1.5e-13, "cl": 0.90}])
    at = lambda v: lk.terms(d, {"b": v})[0]
    assert at(1.5e-13)["chi2"] == pytest.approx(2.7055, abs=1e-3)          # delta chi2 = 2.71 on a 90 % CL limit
    assert at(0.0)["chi2"] == 0 and at(0.75e-13)["chi2"] == pytest.approx(2.7055 / 4, abs=1e-3)
    assert at(1e-13)["raw"] < 0 < at(2e-13)["raw"]                         # the plot edge is the limit itself
    for bad in ({"observable": "b", "lower": 1.0, "cl": 0.9}, {"observable": "b", "upper": 1.0, "cl": 1.2},
                {"observable": "b", "upper": -1.0, "cl": 0.9}, {"observable": "b", "upper": 1.0, "theory": "10%"}):
        with pytest.raises(ValueError):
            lk.parse_data([bad])


def test_theory_and_asymmetric_errors():
    d = lk.parse_data([{"observable": "a", "value": 0.12, "sigma": 0.001, "theory": "10%"},
                       {"observable": "c", "value": 1.0, "sigma": [0.1, 0.2]},
                       {"observable": "e", "value": 5.0, "sigma": 0.3, "theory": 0.4}])
    ts = lk.terms(d, {"a": 0.132, "c": 0.9, "e": 6.0})
    assert ts[0]["pull"] == pytest.approx(0.012 / math.hypot(0.001, 0.0132))
    assert ts[1]["pull"] == pytest.approx(-1.0)                             # below the value: sigma minus
    assert lk.terms(d, {"a": 0.12, "c": 1.2, "e": 5.0})[1]["pull"] == pytest.approx(1.0)
    assert ts[2]["pull"] == pytest.approx(1.0 / 0.5)
    assert d[0].as_dict()["theory_rel"] == pytest.approx(0.1) and "theory_abs" not in d[0].as_dict()
    for bad in ({"observable": "a", "value": 1, "sigma": [0.1]}, {"observable": "a", "value": 1, "sigma": 0.1, "theory": "x"},
                {"observable": "a", "value": 1, "sigma": 0.1, "theory": "10%", "log": True}, {"observable": "a"},
                {"observable": "a", "value": 1}, {"value": 1, "sigma": 1}):
        with pytest.raises(ValueError):
            lk.parse_data([bad])


def test_a_vanishing_prediction_satisfies_a_log_upper_limit():
    """The bug of the old fit: a prediction exactly 0 against an upper limit in log scale gave a huge chi2."""
    d = lk.parse_data([{"observable": "b", "upper": 1e-13}, {"observable": "c", "lower": 1e-13}])
    ts = lk.terms(d, {"b": 0.0, "c": 0.0})
    assert ts[0]["chi2"] == 0 and ts[1]["chi2"] > 1e6


def test_limit_curve(tmp_path):
    f = tmp_path / "lim.csv"
    f.write_text("# m_dm [GeV], sigma [pb]\nm,sigma\n10, 1e-9\n100, 1e-10\n1000, 1e-9\n", encoding="utf-8")
    c = lk.Curve.read("lim.csv", tmp_path)
    assert c.at(100) == pytest.approx(1e-10) and c.at(31.6227766) == pytest.approx(10 ** -9.5, rel=1e-6)   # log-log
    assert c.at(5) is None and c.at(2000) is None                           # never extrapolated
    d = lk.parse_data([{"observable": "s", "upper": {"curve": "lim.csv", "x": "m_dm"}, "cl": 0.9}], tmp_path)
    t = lk.terms(d, {"s": 1e-10, "m_dm": 100.0})[0]
    assert t["chi2"] == pytest.approx(2.7055, abs=1e-3) and t["target"] == pytest.approx(1e-10)
    out = lk.terms(d, {"s": 1.0, "m_dm": 5.0})[0]
    assert out["chi2"] == 0 and out["applied"] is False
    with pytest.raises(KeyError):
        lk.terms(d, {"s": 1.0})
    lin = tmp_path / "lin.dat"
    lin.write_text("0 1\n10 3\n", encoding="utf-8")
    assert lk.Curve.read(lin).at(5) == pytest.approx(2.0)
    for text in ("1 2\n", "1 2\n1 3\n", "1 2\n3 4\nxx yy\n"):
        (tmp_path / "bad.csv").write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            lk.Curve.read(tmp_path / "bad.csv")


ROW = {"BR(mu->egamma)": 2e-13, "BR(mu->3e)": 1e-15, "m(etR)": 200.0, "m(etp)": 240.0, "MINPAR.5": 1e-9,
       "m_dm": 200.0, "y_N[1,2]": 0.5, "dlogL:lfv": -0.25, "flavio:BR(mu->egamma)": 1e-13, "status": "ok"}


def test_expressions():
    assert lk.evaluate("BR(mu->3e) / BR(mu->egamma)", ROW) == pytest.approx(0.005)
    assert lk.evaluate("m(etp) - m(etR)", ROW) == pytest.approx(40.0)
    assert lk.evaluate("log10(MINPAR.5)*2 + max(1, m_dm) - 2**3", ROW) == pytest.approx(174.0)
    assert lk.evaluate("2 * y_N[1,2] + dlogL:lfv", ROW) == pytest.approx(0.75)
    assert lk.evaluate("flavio:BR(mu->egamma) / BR(mu->egamma)", ROW) == pytest.approx(0.5)
    for e in ("2 * y_N[1,2] + dlogL:lfv", "flavio:BR(mu->egamma) / BR(mu->egamma)"):
        lk.check_expression(e)
    with pytest.raises(KeyError):
        lk.evaluate("m(xx) + 1", ROW)
    for bad in ("1/(m_dm - 200)", "log(-m_dm)", "sqrt(-1)", "(-8)**0.5"):
        with pytest.raises(ArithmeticError):
            lk.evaluate(bad, ROW)


@pytest.mark.parametrize("bad", ["__import__('os').system('true')", "m_dm.real", "(1).__class__", "m_dm if 1 else 2",
                                 "[1, 2]", "open('x')", "lambda: 1", "m_dm; 1", "abs(x=1)", "'a'"])
def test_expressions_evaluate_nothing_else(bad):
    with pytest.raises(ValueError):
        lk.check_expression(bad)
    with pytest.raises((ValueError, KeyError)):
        lk.evaluate(bad, ROW)


# ------------------------------------------------------------------ the likelihood block
def test_load_modes_and_blocks(tmp_path):
    y = tmp_path / "m.yaml"
    y.write_text("scan: {}\n", encoding="utf-8")
    like = lk.load(y)
    assert like.mode == "smelli" and like.data == [] and like.min_mass == 1000.0 and not like.uses_data
    with pytest.raises(ValueError):
        lk.load(y, "user")                                            # no data
    y.write_text("likelihood:\n  - {observable: omega_h2, value: 0.12, sigma: 0.003}\n", encoding="utf-8")
    like = lk.load(y)
    assert like.mode == "both" and like.source == "likelihood" and like.uses_smelli and like.uses_data
    assert lk.load(y, "user").mode == "user" and lk.load(y, "smelli").uses_data is False
    y.write_text("likelihood:\n  mode: user\n  eft_min_mass: 2000\n  smelli: {include: lfv, threshold: 0.1}\n"
                 "  data:\n    - {observable: a, upper: 1}\n", encoding="utf-8")
    like = lk.load(y)
    assert (like.mode, like.min_mass, like.smelli["include"], like.smelli["threshold"]) == ("user", 2000.0, ["lfv"], 0.1)
    y.write_text("fit:\n  data:\n    - {observable: zz, value: 1, sigma: 1}\n", encoding="utf-8")
    assert lk.load(y).source == "fit.data" and lk.load(y).mode == "user"     # the old block keeps its meaning
    assert lk.load(y, "both").mode == "both"
    y.write_text("likelihood:\n  smelli: {include: [lfv], exclude: [ewpt]}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lk.load(y)
    y.write_text("likelihood:\n  mode: all\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lk.load(y)
    y.write_text("likelihood: 3\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lk.load(y)
    y.write_text("derived:\n  R: 'm_dm.real'\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lk.load(y)


def test_chi2_combines_smelli_and_data_and_skips_invalid_eft():
    data = lk.parse_data([{"observable": "omega_h2", "value": 0.12, "sigma": 0.01}])
    both = lk.Likelihood(data, mode="both")
    row = {"omega_h2": 0.13, "dchi2_smelli": 2.5, "eft_valid": 1.0}
    c2, ts, sm = both.evaluate(row)
    assert c2 == pytest.approx(3.5) and sm == 2.5 and ts[0]["pull"] == pytest.approx(1.0)
    assert both.chi2({**row, "eft_valid": 0.0}) is None                  # outside the EFT: no chi2
    assert both.chi2({"omega_h2": 0.13, "eft_valid": 1.0}) is None       # the chain failed
    assert lk.Likelihood(data, mode="user").chi2({**row, "eft_valid": 0.0}) == pytest.approx(1.0)
    assert lk.Likelihood([], mode="smelli").chi2(row) == pytest.approx(2.5)
    with pytest.raises(KeyError):
        both.evaluate({"dchi2_smelli": 1.0, "eft_valid": 1.0})


def test_user_data_replace_smelli_observables():
    data = lk.parse_data([{"observable": "BR(mu->egamma)", "upper": 1.5e-13, "cl": 0.9},       # SPheno column
                          {"observable": "BR(mu->3e)", "upper": 1e-12, "cl": 0.9},             # FlavorKit name
                          {"observable": "CR(mu-e, Au)", "upper": 7e-13, "cl": 0.9},
                          {"observable": "omega_h2", "value": 0.12, "sigma": 0.003},
                          {"observable": "R", "value": 1, "sigma": 1, "replaces": "BR(tau->mugamma)"}])
    smelli = {"likelihood_lfv.yaml": ["BR(mu->egamma)", "BR(mu->eee)", "CR(mu->e, Au)", "BR(tau->mugamma)"],
              "likelihood_ewpt.yaml": ["m_W"]}
    like = lk.Likelihood(data, mode="both")
    excl, notes = like.replacements(smelli)
    assert sorted(excl) == ["BR(mu->eee)", "BR(mu->egamma)", "BR(tau->mugamma)", "CR(mu->e, Au)"]
    assert ("BR(mu->3e)", "likelihood_lfv.yaml", "BR(mu->eee)") in notes and len(notes) == 4
    assert lk.Likelihood(data, mode="smelli").replacements(smelli) == ([], [])     # data not used: nothing replaced
    assert lk.smelli_names("flavio:BR(tau->3mu)") == {"BR(tau->3mu)", "BR(tau->mumumu)"}


def test_levels_in_sigmas():
    lv = lk.levels(2)
    assert list(lv) == ["1σ", "2σ", "3σ"]
    assert [round(v, 2) for v in lv.values()] == [2.30, 6.18, 11.83]
    assert [round(v, 3) for v in lk.levels(1).values()] == [1.0, 4.0, 9.0]
    for dof in (1, 2, 3):
        for n in (0.5, 1.0, 2.0, 3.7):
            assert lk.sigma_of_dchi2(lk.dchi2_of_sigma(n, dof), dof) == pytest.approx(n, rel=1e-6)
    assert lk.sigma_of_dchi2(1e27, 2) == lk.MAX_SIGMA and lk.sigma_of_dchi2(-1.0, 2) == 0.0


def test_wrap_adds_derived_and_flags_arithmetic_failures():
    like = lk.Likelihood([], {"d": "1 / (a - 1)", "skipped": "nope + 1"})

    class Ev:
        def __call__(self, v, tag="x"):
            return "ok", {"a": v["x"]}, {}

        def close(self, kill=False):
            self.closed = True
    e = Ev()
    ev = like.wrap(e)
    assert ev({"x": 3.0}, 0)[1] == {"a": 3.0, "d": 0.5}
    status, obs, _ = ev({"x": 1.0}, 1)
    assert status.startswith("derived_failed: d") and "d" not in obs
    ev.close()
    assert e.closed                                                   # the wrapper keeps close()
    assert lk.Likelihood([]).wrap(e) is e


# ------------------------------------------------------------------ neutrino observables
def _pmns(s12, s13, s23, delta=0.7):
    c12, c13, c23 = (math.sqrt(1 - x) for x in (s12, s13, s23))
    s12, s13, s23 = (math.sqrt(x) for x in (s12, s13, s23))
    e = np.exp(-1j * delta)
    return np.array([[c12 * c13, s12 * c13, s13 * e],
                     [-s12 * c23 - c12 * s23 * s13 / e, c12 * c23 - s12 * s23 * s13 / e, s23 * c13],
                     [s12 * s23 - c12 * c23 * s13 / e, -c12 * s23 - s12 * c23 * s13 / e, c23 * c13]])


@pytest.mark.parametrize("masses,normal", [((0.001, 0.0088, 0.0502), True), ((0.0492, 0.05, 0.0005), False)])
def test_neutrino_observables_from_the_weinberg_coefficient(masses, normal):
    from hepmate.steps import matchete as mt
    U = _pmns(0.31, 0.022, 0.57)
    mnu = U.conj() @ np.diag(masses) @ U.conj().T                       # eV
    C = -mnu * 1e-9 / mt.V_EW ** 2                                      # GeV^-1
    vals = {("cllHH", (i + 1, j + 1)): C[i, j] for i in range(3) for j in range(3)}
    o = mt.neutrino_observables(vals)
    assert o["nu_ordering"] == (1.0 if normal else -1.0)
    assert [o["mnu_1"], o["mnu_2"], o["mnu_3"]] == pytest.approx(list(masses), rel=1e-9)
    assert (o["s2_12"], o["s2_13"], o["s2_23"]) == pytest.approx((0.31, 0.022, 0.57), rel=1e-9)
    assert o["dm2_21"] == pytest.approx(masses[1] ** 2 - masses[0] ** 2)
    assert o["dm2_3l"] == pytest.approx(masses[2] ** 2 - masses[0 if normal else 1] ** 2)
    assert mt.neutrino_observables({("ceB", (1, 2)): 1e-9}) == {}
