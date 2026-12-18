"""Z'-explorer at every point of scans, fits and profiles (step Z3): S > 1 is a veto, with a fake SPheno whose
spectrum has a Z' at 2 TeV whose width into s quarks grows with mu_eta2 (so its production does), the fake
Z'-explorer of tests/zprime_fakes.py and the fake EFT chain of test_profile."""
import json
import stat

import pytest

from hepmate import eftchain as ec
from hepmate import likelihood as lk
from hepmate.steps import zprime as zp
from hepmate.workspace import Workspace

from test_profile import BLOCKS, SCOTO, TEMPLATE, fake_chain  # noqa: F401
from zprime_fakes import make_zprime

# Gamma(Z') = 20 GeV, BR(mumu) = 0.2, BR(s sbar) = x = mu_eta2 / 2.5e8, the rest into chi chi*. With the fake tables
# S(mumu) is about 30 x: excluded for mu_eta2 above about 8e6 GeV^2
FAKE_BIN = r"""#!/bin/sh
export LC_ALL=C
e2=$(awk 'toupper($1)=="BLOCK"{b=toupper($2);next} b=="MINPAR"&&$1==6{print $2}' "$1")
n1=$(awk 'toupper($1)=="BLOCK"{b=toupper($2);next} b=="MNIN"&&$1==1&&$2==1{print $3}' "$1")
x=$(awk "BEGIN{print $e2/2.5e8}")
printf 'Block MASS\n 25 1.25E+02 # hh_1\n 1001 %s # etR\n 1012 %s # N_1\n 32 2.0E+03 # VZp\n' "$(awk "BEGIN{print sqrt($e2)}")" "$n1" > "$2"
printf 'Block FlavorKitLFV\n 701 %s # BR(mu->e gamma)\n' "$(awk "BEGIN{print 1e-13*1e6/$e2}")" >> "$2"
printf 'DECAY 32 2.0E+01 # VZp\n %s 2 -3 3\n 2.0E-01 2 -13 13\n %s 2 -50 50\n' "$x" "$(awk "BEGIN{print 0.8-$x}")" >> "$2"
"""


@pytest.fixture
def zws(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE_BIN, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    make_zprime(tmp_path / "zsrc")
    r = zp.install_copy(tmp_path / "zsrc", tmp_path / "Zprime")
    assert r["built"]
    return Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript", zprime=tmp_path / "Zprime")


@pytest.fixture
def zcli(zws, tmp_path, monkeypatch):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: zws)
    monkeypatch.setattr(hm, "_may_have_zprime", lambda spec: True)        # the test model has no second U(1)
    monkeypatch.setattr(ec, "EFTChain", lambda model, ws_, workdir, **kw: fake_chain(model, ws_, workdir, **kw))
    monkeypatch.setenv("HEPMATE_LANG", "en")
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + BLOCKS, encoding="utf-8")
    return hm, spec, zws.root / "results" / "ScotogenicHM"


def expected_excluded(e2):
    return 30.0 * e2 / 2.5e8 > 1.0


# ------------------------------------------------------------------ the likelihood
def test_zprime_veto_in_every_mode():
    like = lk.Likelihood(mode="smelli", zprime=True)
    row = {"eft_valid": 1.0, "dchi2_smelli": 0.5, "zp_allowed": 1.0}
    assert like.chi2(row) == pytest.approx(0.5)
    assert like.chi2({**row, "zp_allowed": 0.0}) is None
    assert like.chi2({k: v for k, v in row.items() if k != "zp_allowed"}) == pytest.approx(0.5)   # no verdict
    assert lk.Likelihood(mode="smelli").chi2({**row, "zp_allowed": 0.0}) == pytest.approx(0.5)   # not used
    data = lk.parse_data([{"observable": "m(etR)", "value": 500, "sigma": 5}])
    assert lk.Likelihood(data, mode="user", zprime=True).chi2({**row, "m(etR)": 505.0, "zp_allowed": 0.0}) is None
    assert lk.why_no_chi2({"zp_allowed": 0.0, "eft_valid": 0.0}) == "zp_excluded"
    assert lk.why_no_chi2({"hb_allowed": 0.0, "zp_allowed": 0.0}) == "hb_excluded"


@pytest.mark.posix_shell
def test_stage_without_a_zprime_and_failing(zws, tmp_path):
    st = zp.ZprimeStage(zws.zprime)
    spc = tmp_path / "s.spc"
    spc.write_text("Block MASS\n 25 1.25E+02 # hh_1\n", encoding="utf-8")
    assert st.point(spc, tmp_path / "r") == ("ok", {}, {})
    spc.write_text("Block MASS\n 32 2.0E+03 # VZp\n", encoding="utf-8")                    # a Z' with no DECAY block
    s, obs, info = st.point(spc, tmp_path / "r")
    assert s == "zprime_failed" and "DECAY" in info["zp_error"]


# ------------------------------------------------------------------ scan, profile, fit
@pytest.mark.posix_shell
def test_scan_gets_the_zprime_columns(zcli, capsys):
    hm, spec, res = zcli
    args = ["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--points", "6", "--method", "grid", "--json"]
    assert hm.main(args + ["--label", "s1"]) == 0
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert "zprime" in out["stages"] and out["ok"] == 6
    rows = [json.loads(x) for x in (res / "scan" / "s1" / "points.jsonl").read_text(encoding="utf-8").splitlines()]
    assert out["zp_excluded"] == sum(1 for r in rows if expected_excluded(r["params"]["mu_eta2"])) > 0
    for r in rows:
        o = r["obs"]
        assert o["zp_allowed"] == (0.0 if expected_excluded(r["params"]["mu_eta2"]) else 1.0)
        assert o["zp_smax"] == o["zp_S_mumu"] and o["zp_width_ratio"] == pytest.approx(0.01)
        assert "zp_S_tautau" in o and r["info"]["zp_channel"] == "mumu"
    assert "Z'-explorer columns at every point" in cap.err + cap.out
    cfg = json.loads((res / "scan" / "s1" / "scan.json").read_text(encoding="utf-8"))
    assert cfg["zprime"]["version"].startswith("2.0")
    assert hm.main(args + ["--label", "s2", "--no-zprime"]) == 0
    out2 = json.loads(capsys.readouterr().out)
    assert "zprime" not in out2["stages"] and "zp_allowed" not in (res / "scan" / "s2" / "points.jsonl").read_text(encoding="utf-8")


@pytest.mark.posix_shell
def test_profile_with_the_zprime_veto(zcli, capsys):
    pytest.importorskip("matplotlib")
    hm, spec, res = zcli
    rc = hm.main(["profile", str(spec), "--label", "p1", "--point", "tev", "--grid", "5", "--adapt", "0", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert rc == 0 and out["nodes_zp_excluded"] > 0 and "zprime_searches_exclude_part_of_the_plane" in out["warnings"]
    nodes = [json.loads(x) for x in (res / "profile" / "p1" / "grid.jsonl").read_text(encoding="utf-8").splitlines() if '"node"' in x]
    vetoed = [g for g in nodes if g["status"] == "ok" and g["obs"].get("zp_allowed") == 0.0]
    assert vetoed and all(g["chi2"] is None for g in vetoed)
    assert all(expected_excluded(g["params"]["mu_eta2"]) for g in vetoed)
    assert "excluded by the Z' searches" in cap.err + cap.out
    from hepmate import profile as pf
    pts = pf.points(*pf.load_grid(res / "profile" / "p1"))
    assert sum(pts["zp_excluded"]) == len(vetoed)
    assert (res / "profile" / "p1" / "plots" / "plane.png").read_bytes()[:4] == b"\x89PNG"
    assert hm.main(["plot", str(spec), "p1", "--out", str(res / "profile" / "p1" / "plots" / "again.png")]) == 0
    # two workers, each running Z'-explorer in its own folder, give the same nodes
    assert hm.main(["profile", str(spec), "--label", "p2", "--point", "tev", "--grid", "5", "--adapt", "0",
                    "--jobs", "2", "--no-plot", "--json"]) == 0
    capsys.readouterr()
    nodes2 = {tuple(g["node"]): g for g in (json.loads(x) for x in (res / "profile" / "p2" / "grid.jsonl")
                                             .read_text(encoding="utf-8").splitlines() if '"node"' in x)}
    for g in nodes:
        assert nodes2[tuple(g["node"])]["obs"].get("zp_allowed") == g["obs"].get("zp_allowed")
    assert (res / "profile" / "p2" / "work" / "w1" / "zprime" / "output" / "1.dat").is_file()


@pytest.mark.posix_shell
def test_fit_avoids_the_points_the_zprime_searches_exclude(zcli, capsys):
    hm, spec, res = zcli
    rc = hm.main(["fit", str(spec), "--label", "f1", "--point", "tev", "--param", "mu_eta2=4e5:2.5e7:log",
                  "--max-evals", "30", "--include", "lfv", "--json"])
    cap = capsys.readouterr().out
    out = json.loads(cap[cap.index('{\n "method"'):])
    assert rc == 0 and out["zp_excluded"] > 0
    assert out["best"]["observables"]["zp_allowed"] == 1.0


def test_zone_edge_of_the_zprime_searches_is_the_contour_of_smax():
    """In the smooth drawing the edge of the zone of the Z' searches is the line S_max = 1 (log10 S_max interpolated
    as the chi2 is), not the half-way line between the nodes on both sides (15 Dec 2026, a B-L plane)."""
    pytest.importorskip("matplotlib")
    pytest.importorskip("scipy")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.tri as mtri
    import numpy as np
    from hepmate import plot as pl
    g = np.linspace(0.0, 1.0, 5)
    X, Y = (a.ravel() for a in np.meshgrid(g, g))
    L = 4 * (X - 0.6)                                  # S_max = 1 at x = 0.6, between the nodes 0.5 and 0.75
    ind = (L > 0).astype(float)
    tri = mtri.Triangulation(X, Y)
    fine = pl._Fine(X, Y, False, False, n=161)
    fig, ax = plt.subplots()
    G = pl._zone(ax, mtri, X, Y, tri, ind, np.zeros_like(X), pl.ZP_EXCLUDED, "-.", fine, L)
    G0 = pl._zone(ax, mtri, X, Y, tri, ind, np.zeros_like(X), pl.ZP_EXCLUDED, "-.", fine)
    plt.close(fig)
    row = fine.n // 2
    cross = lambda F: float(fine.GX[row][np.argmax(F[row] > 0.5)])
    assert abs(cross(G) - 0.6) < 0.01                  # the contour of S_max = 1
    assert abs(cross(G0) - 0.625) < 0.02               # without S_max: half-way between the nodes


@pytest.mark.posix_shell
def test_profile_of_vetoes_only_without_data(zcli, capsys, tmp_path):
    """--likelihood user with no data: a profile of the Z' veto alone (no datum invented to be allowed to run); the
    plot fills the allowed region up to the zone and names it; without a veto it is still an error."""
    pytest.importorskip("matplotlib")
    hm, spec, res = zcli
    text = spec.read_text(encoding="utf-8")
    import re
    bare = tmp_path / "bare.yaml"
    bare.write_text(re.sub(r"\nlikelihood:.*?(?=\n\S)", "", text, flags=re.S), encoding="utf-8")
    rc = hm.main(["profile", str(bare), "--label", "v1", "--point", "tev", "--grid", "5", "--adapt", "0",
                  "--likelihood", "user", "--best-evals", "0", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert rc == 0 and "vetoes_only" in out["warnings"] and out["nodes_zp_excluded"] > 0
    assert out["zp_edge"] and "Edge of the zone of the Z' searches" in cap.err + cap.out
    assert "the region that the vetoes allow" in cap.err + cap.out
    for style in ("paper", "diagnostic"):
        o = res / "profile" / "v1" / "plots" / f"{style}.png"
        assert hm.main(["plot", str(bare), "v1", "--style", style, "--out", str(o)]) == 0 and o.is_file()
    capsys.readouterr()
    rc = hm.main(["profile", str(bare), "--label", "v2", "--point", "tev", "--grid", "3", "--adapt", "0",
                  "--likelihood", "user", "--no-zprime", "--json"])
    cap = capsys.readouterr()
    assert rc == 2 and "a veto at every point" in cap.err + cap.out
