"""HiggsTools at every point of scans, fits and profiles (step H3): HiggsBounds as a veto, HiggsSignals as a term
that replaces smelli's higgs sector, with a fake SPheno that writes the HiggsBounds-5 files, the fake HiggsTools of
tests/higgstools_fakes.py (run through the persistent Python process) and the fake EFT chain of test_profile."""
import json
import stat

import pytest

from hepmate import eftchain as ec
from hepmate import likelihood as lk
from hepmate.workspace import Workspace

from higgstools_fakes import make_higgstools
from test_higgstools import DATA
from test_profile import BLOCKS, REAL_CHAIN, SCOTO, SMELLI_OBS, TEMPLATE, FakeKernel, FakeSmelli  # noqa: F401

# m_h grows with mu_eta2 (as the eta loops make it do in the Scotogenic model): 124.67 GeV at the lower edge of the
# box, about 133 GeV at the upper one; the fake HiggsBounds excludes m_h >= 130 GeV
FAKE_BIN = f"""#!/bin/sh
export LC_ALL=C
e2=$(awk 'toupper($1)=="BLOCK"{{b=toupper($2);next}} b=="MINPAR"&&$1==6{{print $2}}' "$1")
n1=$(awk 'toupper($1)=="BLOCK"{{b=toupper($2);next}} b=="MNIN"&&$1==1&&$2==1{{print $3}}' "$1")
hb=$(awk 'toupper($1)=="BLOCK"{{b=toupper($2);next}} b=="SPHENOINPUT"&&$1==76{{print $2}}' "$1")
mh=$(awk "BEGIN{{print 124.67 + 5*log($e2/4e5)/log(10)}}")
printf 'Block MASS\\n 25 %s # hh\\n 1001 %s # etR\\n 1012 %s # N_1\\n' "$mh" "$(awk "BEGIN{{print sqrt($e2)}}")" "$n1" > "$2"
printf 'Block FlavorKitLFV\\n 701 %s # BR(mu->e gamma)\\n' "$(awk "BEGIN{{print 1e-13*1e6/$e2}}")" >> "$2"
if [ "$hb" = "2" ]; then
  cp {DATA}/*.dat .
  printf '1  %s  0.38218910E-02\\n' "$mh" > MH_GammaTot.dat
fi
"""

SMELLI_WITH_HIGGS = {**SMELLI_OBS, "likelihood_higgs.yaml": ["mu_gg(h->gammagamma)"]}


class FakeSmelliHiggs(FakeSmelli):
    """The fake smelli with a higgs sector that changes a lot (it must not be used when HiggsTools is)."""
    def evaluate(self, req, timeout=None):
        if req.get("op") == "observables":
            return {"observables": SMELLI_WITH_HIGGS}
        out = super().evaluate(req, timeout)
        if not req.get("sectors") or "likelihood_higgs.yaml" in req["sectors"]:
            dll = out["delta_log_likelihood"]
            dll["likelihood_higgs.yaml"] = -7.0
            dll["global"] += -7.0
        return out


@pytest.fixture
def hws(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE_BIN, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ht = tmp_path / "HiggsTools"
    py = make_higgstools(ht)
    return Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript", higgstools=ht, higgstools_python=str(py))


@pytest.fixture
def hcli(hws, tmp_path, monkeypatch):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: hws)
    smellis = []

    def chain(model, ws_, workdir, **kw):
        c = REAL_CHAIN(model, ws_, workdir, matchete_session=FakeKernel(), smelli_session=FakeSmelliHiggs(), **kw)
        smellis.append(c.py_session)
        return c
    monkeypatch.setattr(ec, "EFTChain", chain)
    monkeypatch.setenv("HEPMATE_LANG", "en")
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + BLOCKS, encoding="utf-8")
    return hm, spec, hws.root / "results" / "ScotogenicHM", smellis


# ------------------------------------------------------------------ the likelihood
def test_veto_and_higgssignals_term():
    like = lk.Likelihood(mode="smelli", higgstools=True)
    row = {"eft_valid": 1.0, "dchi2_smelli": 0.5, "hb_allowed": 1.0, "dchi2_hs": 1.25}
    assert like.chi2(row) == pytest.approx(1.75)
    assert like.chi2({**row, "hb_allowed": 0.0}) is None                      # the veto
    assert like.chi2({**row, "eft_valid": 0.0}) is None                       # outside the EFT: still no chi2
    assert like.chi2({k: v for k, v in row.items() if k != "dchi2_hs"}) is None
    assert lk.Likelihood(mode="smelli").chi2({**row, "hb_allowed": 0.0}) == pytest.approx(0.5)   # no HiggsTools
    data = lk.parse_data([{"observable": "m(etR)", "value": 500, "sigma": 5}])
    user = lk.Likelihood(data, mode="user", higgstools=True)
    assert not user.uses_higgs                                                 # HiggsSignals only with smelli
    assert user.chi2({**row, "m(etR)": 505.0}) == pytest.approx(1.0)
    assert user.chi2({**row, "m(etR)": 505.0, "hb_allowed": 0.0}) is None    # the veto in every mode
    assert lk.why_no_chi2({"hb_allowed": 0.0, "eft_valid": 0.0}) == "hb_excluded"
    assert lk.why_no_chi2({"eft_valid": 0.0}) == "eft_not_valid" and lk.why_no_chi2({}) is None


# ------------------------------------------------------------------ scan, profile, fit and plots
@pytest.mark.posix_shell
def test_scan_gets_the_higgstools_columns(hcli, capsys):
    hm, spec, res, _ = hcli
    args = ["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--points", "6", "--method", "grid", "--json"]
    # not run by default, even when it is set up (decision of the user, 9 Dec 2026)
    assert hm.main(args + ["--label", "s0"]) == 0
    assert "higgstools" not in json.loads(capsys.readouterr().out)["stages"]
    args.append("--higgstools")
    assert hm.main(args + ["--label", "s1"]) == 0
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert "higgstools" in out["stages"] and out["ok"] == 6
    assert 0 < out["hb_excluded"] < 6 and out["mh_outside"] > 0
    rows = [json.loads(x) for x in (res / "scan" / "s1" / "points.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in rows:
        o = r["obs"]
        mh = o["m(hh)"]
        assert o["hb_allowed"] == (1.0 if mh < 130.0 else 0.0)
        assert o["dchi2_hs"] == pytest.approx((max(0.0, abs(mh - 125.25) - 2.0) / 0.17) ** 2   # the reference
                                              + 200.0 * (1.0334 - 1.0) ** 2, rel=1e-3)     # pays nothing
        assert "chi2" not in r                                              # a scan without a likelihood
    assert "HiggsTools ready" in cap.err + cap.out
    cfg = json.loads((res / "scan" / "s1" / "scan.json").read_text(encoding="utf-8"))
    assert cfg["higgstools"]["mass_unc"] == 2.0 and cfg["higgstools"]["sm_mass"] == 125.09
    assert hm.main(args + ["--label", "s2", "--no-higgstools"]) == 0
    out2 = json.loads(capsys.readouterr().out)
    assert "higgstools" not in out2["stages"]
    assert "hb_allowed" not in json.loads((res / "scan" / "s2" / "points.jsonl").read_text(encoding="utf-8").splitlines()[0])["obs"]
    assert hm.main(args + ["--label", "s3", "--mass-unc", "10"]) == 0
    out3 = json.loads(capsys.readouterr().out)
    assert out3["mh_outside"] == 0                                          # a window of 10 GeV holds every point


@pytest.mark.posix_shell
def test_profile_with_veto_and_without_the_higgs_sector(hcli, capsys):
    pytest.importorskip("matplotlib")
    hm, spec, res, smellis = hcli
    rc = hm.main(["profile", str(spec), "--label", "p1", "--point", "tev", "--grid", "5", "--adapt", "0", "--higgstools",
                  "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert rc == 0 and out["nodes_hb_excluded"] > 0 and "higgsbounds_excludes_part_of_the_plane" in out["warnings"]
    assert out["mh_outside"] > 0
    cfg = json.loads((res / "profile" / "p1" / "profile.json").read_text(encoding="utf-8"))
    assert "higgs" not in cfg["smelli_candidates"] and "higgs" not in cfg["smelli_sectors"]
    for s in smellis:                                                      # smelli was never asked for its higgs sector
        for req in s.requests:
            assert "likelihood_higgs.yaml" not in (req.get("sectors") or ["?"])
    nodes = [json.loads(x) for x in (res / "profile" / "p1" / "grid.jsonl").read_text(encoding="utf-8").splitlines() if '"node"' in x]
    vetoed = [g for g in nodes if g["status"] == "ok" and g["obs"].get("hb_allowed") == 0.0]
    assert vetoed and all(g["chi2"] is None for g in vetoed)
    good = [g for g in nodes if g["chi2"] is not None]
    assert good and all(g["chi2"] == pytest.approx(g["obs"]["dchi2_smelli"] + g["obs"]["dchi2_hs"]) for g in good)
    assert "HiggsSignals Δχ²" in cap.err + cap.out and "excluded by HiggsBounds" in cap.err + cap.out
    from hepmate import profile as pf
    pts = pf.points(*pf.load_grid(res / "profile" / "p1"))
    assert sum(pts["hb_excluded"]) == len(vetoed)
    assert (res / "profile" / "p1" / "plots" / "plane.png").read_bytes()[:4] == b"\x89PNG"
    # a plot of the scan points rebuilds the likelihood of the run, HiggsTools included
    assert hm.main(["plot", str(spec), "p1", "--out", str(res / "profile" / "p1" / "plots" / "again.png")]) == 0
    # two workers share one HiggsTools process and give the same nodes
    assert hm.main(["profile", str(spec), "--label", "p2", "--point", "tev", "--grid", "5", "--adapt", "0", "--jobs", "2",
                    "--no-plot", "--higgstools", "--json"]) == 0
    capsys.readouterr()
    nodes2 = {tuple(g["node"]): g for g in (json.loads(x) for x in (res / "profile" / "p2" / "grid.jsonl")
                                             .read_text(encoding="utf-8").splitlines() if '"node"' in x)}
    for g in nodes:
        assert nodes2[tuple(g["node"])]["obs"].get("hb_allowed") == g["obs"].get("hb_allowed")
        assert nodes2[tuple(g["node"])]["chi2"] == (None if g["chi2"] is None else pytest.approx(g["chi2"]))


@pytest.mark.posix_shell
def test_fit_avoids_the_vetoed_points(hcli, capsys):
    hm, spec, res, _ = hcli
    assert hm.main(["fit", str(spec), "--label", "f0", "--point", "tev"]) == 2          # no parameters: a message
    capsys.readouterr()
    rc = hm.main(["fit", str(spec), "--label", "f1", "--point", "tev", "--param", "mu_eta2=4e5:2.5e7:log",
                  "--max-evals", "30", "--include", "lfv", "--higgstools", "--json"])
    cap = capsys.readouterr().out
    res_ = json.loads(cap[cap.index('{\n "method"'):])
    assert rc == 0 and res_["hb_excluded"] > 0
    assert res_["best"]["observables"]["hb_allowed"] == 1.0
    assert res_["best"]["chi2"] == pytest.approx(res_["best"]["observables"]["dchi2_smelli"]
                                                 + res_["best"]["observables"]["dchi2_hs"])


def test_plane_plot_with_no_triangle_of_nodes_with_chi2(tmp_path):
    """One column of nodes with chi2 between vetoed and failed ones (the first real H3 run): no region can be
    contoured, so the nodes are drawn as squares instead of failing (matplotlib refused the triangulation)."""
    pytest.importorskip("matplotlib")
    import math
    from hepmate import plot as pl
    xs, ys = [1e6 * 10 ** (0.4 * i) for i in range(6)], [1000 * 10 ** (0.2 * j) for j in range(6)]
    pts = {k: [] for k in ("x", "y", "u", "v", "chi2", "eft_valid", "failed", "hb_excluded")}
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            failed, chi = i == 0 or j >= 3, i == 4 and j < 3
            pts["x"].append(x), pts["y"].append(y), pts["u"].append(i / 5), pts["v"].append(j / 5)
            pts["chi2"].append(3.03 if chi else math.nan)
            pts["failed"].append(1.0 if failed and not chi else 0.0)
            pts["eft_valid"].append(1.0)
            pts["hb_excluded"].append(0.0 if failed or chi else 1.0)
    pts.update(raw=[], logx=True, logy=True, xname="mu_eta2", yname="M_N[1]")
    report = {}
    out = tmp_path / "plane.png"
    pl.make_plane_plot(pts, out, chi2_ref=0.0, report=report)
    assert out.read_bytes()[:4] == b"\x89PNG" and report["regions"] == "nodes_only"
    pl.make_plane_plot(pts, tmp_path / "lines.png", chi2_ref=0.0, fill=False)          # the lines version too
