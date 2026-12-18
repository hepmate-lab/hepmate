"""The zprime step (Z'-explorer), with a fake Z'-explorer (tests/zprime_fakes.py) that does what the real program's
code does, and SPheno-like spectra of a Z' written by hand. The real Z'-explorer has not run in these tests."""
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from hepmate.steps import zprime as zp

from zprime_fakes import make_zprime, spectrum

ROOT = Path(__file__).resolve().parents[1]
DARKBS = ROOT / "examples" / "darkbs.yaml"
NAME = "DarkBSHM"


def run(*args, cwd, env=None):
    e = {**os.environ, "PYTHONPATH": str(ROOT), "HEPMATE_LANG": "en", **(env or {})}
    return subprocess.run([sys.executable, "-m", "hepmate", *map(str, args)], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", env=e)


def _rows(out):
    d = json.loads(out)
    return {x["name"]: x for x in (d["checks"] if isinstance(d, dict) else d)}


# ----------------------------------------------------------------------------- pieces
def test_channels_and_widths():
    assert zp._channel([-13, 13]) == "mu" and zp._channel([2, -2]) == "u" and zp._channel([-6, 6]) == "t"
    assert zp._channel([-12, 14]) == "nunu" and zp._channel([12, 12]) == "nunu"
    assert zp._channel([-24, 24]) == "WW" and zp._channel([25, 23]) == "Zh"
    assert zp._channel([-13, 17]) is None and zp._channel([-50, 50]) is None and zp._channel([23, 35]) is None
    assert zp._channel([-18, 18]) is None and zp._channel([1, 2, 3]) is None        # heavy neutrinos, 3 bodies
    text = spectrum()
    assert zp.find_zprime(text) == 32 and zp.find_zprime(text, 99) is None
    assert zp.find_zprime(spectrum(zp=False)) is None
    w = zp.partial_widths(text, 32)
    assert w["mass"] == 4000.0 and w["total"] == 40.0
    assert math.isclose(w["channels"]["mu"], 12.0) and math.isclose(w["channels"]["nunu"], 2.4)
    assert math.isclose(w["channels"]["WW"], 1.2) and math.isclose(w["channels"]["Zh"], 1.2)
    # chi chi*, mu E4 and what SPheno did not print go to Gamma(xx): the total width is SPheno's
    assert math.isclose(w["xx"], 40.0 - sum(w["channels"].values()))
    assert math.isclose(w["br_sum"], 0.9511, rel_tol=1e-9)
    assert sorted(ids for ids, _ in w["xx_detail"]) == [[-50, 50], [-13, 17]]
    # the DECAY1L block (one-loop decays) is not read as the tree-level one
    assert len(zp.partial_widths(text, 32)["xx_detail"]) == 2


def test_card_gives_back_the_widths():
    """The couplings of the card turn back into SPheno's widths with Z'-explorer's own formulas (also the top)."""
    w = zp.partial_widths(spectrum(), 32)
    card = zp.card_row(w)
    assert len(card) == 26 and card[0] == 4.0 and card[22:25] == [0.0, 0.0, 0.0]
    back = zp.expected_widths(card)
    for i, f in enumerate(zp.CARD_FERMIONS):
        assert math.isclose(back[i], w["channels"].get(f, 0.0) / 1000, rel_tol=1e-12), f
    assert card[1] == card[2] > 0                            # g_L = g_R
    total = sum(back) + card[19] + card[20] + card[21] + card[25]
    assert math.isclose(total, 0.040, rel_tol=1e-12)         # Z'-explorer's total width = SPheno's


@pytest.mark.posix_shell
def test_ranges_and_prepare(tmp_path):
    z = make_zprime(tmp_path / "src")
    assert zp.program_dir(tmp_path / "src") == z and zp.program_dir(z) == z and zp.program_dir(tmp_path) is None
    r = zp.in_range(z, 4.0)
    assert r["jj"] and r["mumu"] and r["WW"] and r["production"] and not r["tautau"]      # tautau ends at 3.99
    r = zp.in_range(z, 6.0)
    assert r["jj"] and r["tt"] and not r["ee"] and not r["bb"]
    assert not zp.in_range(z, 9.0)["production"]
    run_dir = zp.prepare(z, tmp_path / "run", [[1.0] * 26])
    assert (run_dir / "cards" / "sim_card_1.dat").is_symlink() and (run_dir / "incard" / "card_1.dat").is_file()
    assert not (z / "incard" / "card_1.dat").exists()          # the program's own folder is not written


@pytest.fixture
def work(tmp_path):
    """A work folder with the DarkBS example, a SPheno spectrum with a Z' and the fake Z'-explorer added with
    init --zprime-src (which 'compiles' it)."""
    from hepmate.workspace import create_workspace
    ws = tmp_path / "w"
    create_workspace(ws)
    shutil.copy(DARKBS, ws / "models" / "darkbs.yaml")
    dest = ws / "results" / NAME / "spheno"
    dest.mkdir(parents=True)
    (dest / f"SPheno.spc.{NAME}").write_text(spectrum(), encoding="utf-8")
    make_zprime(tmp_path / "zsrc")
    r = run("init", ws, "--zprime-src", tmp_path / "zsrc", cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    return ws


@pytest.mark.posix_shell
def test_init_doctor_and_status(work, tmp_path):
    cfg = yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8"))
    assert cfg["zprime"] == "tools/Zprime" and (work / "tools" / "Zprime" / "program.out").is_file()
    assert (work / "tools" / "Zprime" / "VERSION").read_text(encoding="utf-8").startswith("2.0")
    r = run("init", work, "--zprime-src", tmp_path / "zsrc", cwd=tmp_path)          # already there
    assert r.returncode == 3 and "--force" in r.stderr
    r = run("doctor", "--json", "--workspace", work, cwd=work)
    row = _rows(r.stdout)["Z'-explorer"]
    assert row["status"] == "ok" and row["version"].startswith("2.0")
    (work / "tools" / "Zprime" / "program.out").unlink()
    r = run("doctor", "--json", "--workspace", work, cwd=work)
    row = _rows(r.stdout)["Z'-explorer"]
    assert row["status"] == "missing" and "not compiled" in row["detail"]


@pytest.mark.posix_shell
def test_zprime_excluded(work):
    r = run("zprime", "models/darkbs.yaml", cwd=work)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "EXCLUDED" in r.stdout and "μμ" in r.stdout and "no limit at this mass" in r.stdout      # ττ
    assert "4.89% of the width" in r.stdout and "μμ 12" in r.stdout and "uu 2" in r.stdout   # labels of the widths
    assert "predicts no production" not in r.stdout
    out = work / "results" / NAME / "zprime"
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["ok"] and s["pdg"] == 32 and s["allowed"] is False and s["channel_max"] == "mumu"
    assert s["S_max"] == max(s["S"][c] for c in s["searches_with_limit"]) > 1
    assert "tautau" not in s["searches_with_limit"] and s["in_range"]["production"]
    assert s["width_check"] < 1e-6                         # the widths came back from the program unchanged
    assert math.isclose(s["width_ratio"], 0.01, rel_tol=1e-6)
    for f in ("zprime_card.dat", "zprime_output.dat", "zprime_widths.dat", "zprime.log"):
        assert (out / f).is_file()
    # the S of the summary is the program's: sigma x BR / sigma_lim with the fake tables
    g2 = 24 * math.pi * 0.002 / (3 * 4.0)
    sigma = g2 * sum((100.0, 50.0, 10.0, 8.0, 5.0)) * math.exp(-1.5 * 4.0)
    ms = [0.23 + (5.40 - 0.23) * i / 199 for i in range(200)]
    m_near = min(ms, key=lambda m: abs(4.0 - m))
    lim = float(f"{6e-3 * math.exp(-1.1 * float(f'{m_near:.4f}')):.6e}")
    assert math.isclose(s["S"]["mumu"], sigma * 0.30 / lim, rel_tol=1e-4)      # tables with 7 digits
    # status and the JSON of the step
    from hepmate import runinfo
    from hepmate.workspace import load_workspace
    st = runinfo.status(load_workspace(work), work / "models" / "darkbs.yaml")
    row = next(x for x in st["rows"] if x["key"] == "zprime")
    assert row["state"] == "ok" and row["point"] == "base" and row["stage"] == "Z'-explorer"
    assert runinfo.program_versions(load_workspace(work), "zprime")["Z'-explorer"].startswith("2.0")
    r = run("zprime", "models/darkbs.yaml", "--json", cwd=work)
    assert json.loads(r.stdout)["summary"]["allowed"] is False


@pytest.mark.posix_shell
@pytest.mark.parametrize("kw, reason", [
    ({"brs": {(-2, 2): 1e-6, (-1, 1): 1e-6, (-13, 13): 0.1, (-50, 50): 0.899998}}, None),       # allowed
    ({"mass": 9000.0, "total": 90.0}, "mass_outside_tables"),
    ({"total": 400.0}, "wide"),
    ({"mass": 7500.0, "total": 75.0}, "no_search_at_this_mass"),
])
def test_zprime_verdicts(work, kw, reason):
    (work / "results" / NAME / "spheno" / f"SPheno.spc.{NAME}").write_text(spectrum(**kw), encoding="utf-8")
    r = run("zprime", "models/darkbs.yaml", cwd=work)
    assert r.returncode == 0, r.stdout + r.stderr
    s = json.loads((work / "results" / NAME / "zprime" / "summary.json").read_text(encoding="utf-8"))
    assert s["reason"] == reason
    if reason is None:
        assert s["allowed"] is True and s["S_max"] < 1 and "Allowed" in r.stdout
    else:
        assert s["allowed"] is None and "no verdict" in r.stdout and s["reason_text"]


@pytest.mark.posix_shell
def test_zprime_without_zprime_or_tool(work, tmp_path):
    (work / "results" / NAME / "spheno" / f"SPheno.spc.{NAME}").write_text(spectrum(zp=False), encoding="utf-8")
    r = run("zprime", "models/darkbs.yaml", cwd=work)
    assert r.returncode == 0 and "no Z' in the spectrum" in r.stdout
    assert json.loads((work / "results" / NAME / "zprime" / "summary.json").read_text(encoding="utf-8"))["skipped"] == "no_zprime"
    from hepmate.workspace import create_workspace
    create_workspace(tmp_path / "bare")
    shutil.copy(DARKBS, tmp_path / "bare" / "models" / "darkbs.yaml")
    r = run("zprime", "models/darkbs.yaml", cwd=tmp_path / "bare")
    assert r.returncode == 2 and "--zprime-src" in r.stderr
    (work / "results" / NAME / "spheno" / f"SPheno.spc.{NAME}").unlink()
    r = run("zprime", "models/darkbs.yaml", cwd=work)
    assert r.returncode == 2 and "spheno models/darkbs.yaml --run" in r.stderr


def test_all_has_the_stage():
    from hepmate import pipeline
    st = pipeline.BY_NAME["zprime"]
    assert st.needs == ("spheno",) and st.tool == "zprime" and "zprime" in pipeline.BASE_STAGES
    from hepmate.steps import get
    assert get("zprime").tool == "Z'-explorer"
    from hepmate.runinfo import _has_extra_u1                # a zprime row in hepmate status only with a Z'
    assert _has_extra_u1(DARKBS.read_text(encoding="utf-8")) and not _has_extra_u1((ROOT / "examples" / "scotogenic.yaml").read_text(encoding="utf-8"))


def test_darkbs_has_a_point_and_spheno_warns_without_one():
    """Z0: the DarkBS example gives SPheno its benchmark; a YAML without any point is told before SPheno runs."""
    from hepmate.spec import load_model
    from hepmate.steps import spheno as sp
    a = sp.yaml_assignments(load_model(DARKBS))
    assert ("MINPAR", (20,), 1.0) in a and ("MINPAR", (21,), 4000.0) in a and ("LAMLIN", (2,), 1.0) in a
    assert sp.gives_point(a)
    z = sp.yaml_assignments(load_model(DARKBS), point="zveto")          # the point that exercises the veto
    assert ("MINPAR", (20,), 0.2) in z and ("MINPAR", (21,), 2000.0) in z and ("LAMQIN", (3,), 0.3) in z
    d = yaml.safe_load(DARKBS.read_text(encoding="utf-8"))
    d.pop("parameters")
    assert not sp.gives_point(sp.yaml_assignments(_load(d)))
    assert sp.gives_point([("SPHENOINPUT", (76,), 2), ("MINPAR", (1,), 0.1)])
    assert not sp.gives_point([("MODSEL", (1,), 0), ("SPHENOINPUT", (78,), 1)])


def _load(d):
    import tempfile
    from hepmate.spec import load_model
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        yaml.safe_dump(d, f)
    try:
        return load_model(f.name)
    finally:
        os.unlink(f.name)


def test_darkbs_reference_input_matches_parameters():
    """The parameters: block of darkbs.yaml is the benchmark of the reference input, entry by entry."""
    from hepmate.spec import load_model
    from hepmate import params
    from hepmate.slha import read
    ref = read(ROOT / "tests" / "data" / "reference" / "darkbs" / "LesHouches.in.DarkBS")
    for block, key, value in params.slha_assignments(load_model(DARKBS)):
        assert math.isclose(ref.get(block, *key), value, rel_tol=1e-12, abs_tol=1e-15), (block, key)


@pytest.mark.posix_shell
def test_zprime_without_quark_couplings(work):
    """A Z' with no width into u, d, c, s, b (as the DarkBS benchmark, 2 Dec 2026: the quark ones are below SPheno's
    output threshold): no production, and the output says so instead of a silent S = 0."""
    brs = {(-13, 13): 0.03, (-14, 14): 0.03, (-7, 7): 0.5, (-8, 8): 0.44}
    (work / "results" / NAME / "spheno" / f"SPheno.spc.{NAME}").write_text(spectrum(total=40.0, brs=brs), encoding="utf-8")
    r = run("zprime", "models/darkbs.yaml", cwd=work)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "predicts no production" in r.stdout
    s = json.loads((work / "results" / NAME / "zprime" / "summary.json").read_text(encoding="utf-8"))
    assert s["no_production"] is True and s["S_max"] == 0.0
    assert any("no production" in n for n in s["notes"])


def test_a_verdict_of_the_jj_or_bb_search_is_flagged(tmp_path):
    """16 Dec 2026 (example 3: the bb limit at 4 TeV about 23 times the jj one): the jj and bb tables of Z'-explorer
    are limits on sigma x A x BR and sigma x A x eff_b x BR, compared with sigma x BR; a verdict set by them is
    flagged, unless the copy of Z'-explorer no longer has the line that multiplies sigma x BR(bb) alone."""
    from hepmate import limitations as lim
    res = lambda ch, allowed=False: {"judge": {"allowed": allowed, "channel_max": ch, "S_max": 2.5},
                                      "in_range": {c: True for c in ("jj", "bb", "tt", "ee", "mumu", "tautau",
                                                                     "WW", "Zh")}, "widths": {}}
    assert [i for i, _ in lim.zprime_checks(res("bb"))] == ["zprime.dijet_acceptance"]
    assert [i for i, _ in lim.zprime_checks(res("jj", True))] == ["zprime.dijet_acceptance"]
    assert lim.zprime_checks(res("mumu")) == []
    assert lim.zprime_checks(res("bb", None)) == []                       # no verdict: nothing to qualify
    prog = tmp_path / "zpe" / "lib" / "program.cpp"
    prog.parent.mkdir(parents=True)
    prog.write_text("      xsBRsim[11*r + 2]=sigmasim[r]*BR[12*r+1];//bb\n", encoding="utf-8")
    assert lim.applies("zprime.dijet_acceptance", tmp_path / "zpe") is True
    prog.write_text("      xsBRsim[11*r + 2]=sigmasim[r]*BR[12*r+1]*acc_bb[r];//bb\n", encoding="utf-8")
    assert lim.applies("zprime.dijet_acceptance", tmp_path / "zpe") is False
