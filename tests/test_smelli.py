"""smelli step: helpers, the script's JSON helper and the command with a fake python."""
import json
from hepmate.i18n import t as tr
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hepmate.steps import smelli_step as ss
from fakeexe import fake_program

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"

OUT = {
    "delta_log_likelihood": {"global": -0.1235, "likelihood_lfv.yaml": -0.1277, "likelihood_ewpt.yaml": 0.0023,
                             "fast_likelihood_quarks.yaml": 0.0023},
    "delta_chi2": {"global": 0.247, "likelihood_lfv.yaml": 0.2555, "likelihood_ewpt.yaml": -0.0045,
                   "fast_likelihood_quarks.yaml": -0.0046},
    "n_observables": {"likelihood_lfv.yaml": 44, "likelihood_ewpt.yaml": 31, "fast_likelihood_quarks.yaml": 306},
    "p_values": {}, "n_wcxf": 282, "warnings": [], "unmapped": [], "dropped": [],
    "observables": [{"observable": "BR(mu->egamma)", "theory": 1.29e-13, "experiment": 0.0, "pull exp.": 0.505,
                     "pull SM": 0.505},
                    {"observable": "m_W", "theory": 80.355, "experiment": 80.38, "pull exp.": 2.0, "pull SM": -0.069}],
    "versions": {"smelli": "2.4.3", "flavio": "2.7.1", "wilson": "2.5.2"}}


def test_likelihood_file_and_short():
    assert ss.likelihood_file("lfv") == "likelihood_lfv.yaml"
    assert ss.likelihood_file("likelihood_ewpt") == "likelihood_ewpt.yaml"
    assert ss.likelihood_file("fast_likelihood_leptons") == "fast_likelihood_leptons.yaml"
    assert ss.likelihood_file("likelihood_lept.yaml") == "likelihood_lept.yaml"
    assert ss.short("likelihood_lfv.yaml".replace(".yaml", "")) == "lfv"
    assert ss.short("fast_likelihood_quarks") == "fast:quarks"
    assert ss.short("global") == "global"


def test_sector_rows_and_verdict():
    rows = ss.sector_rows(OUT)
    assert rows[0][0] == "global" and rows[0][3] == 44 + 31 + 306
    assert rows[1][0] == "likelihood_lfv.yaml"                       # most disfavoured sector first
    assert ss.verdict(-0.5) == tr("worse than the SM") and ss.verdict(0.5) == tr("better than the SM")
    assert ss.verdict(0.01) == tr("indistinguishable from the SM")
    assert ss.short("lfv.yaml") == "lfv" and ss.short("fast_likelihood_quarks.yaml") == "fast:quarks"


def test_global_number_of_observables_is_not_counted_twice():
    """smelli's number_observations_dict has a 'global' entry: the global row uses it instead of adding it up again."""
    res = dict(OUT, n_observables={"global": 381, "likelihood_lfv.yaml": 44, "likelihood_ewpt.yaml": 31,
                                   "fast_likelihood_quarks.yaml": 306})
    assert ss.sector_rows(res)[0][3] == 381
    assert [r[3] for r in ss.sector_rows(res)[1:]].count(None) == 0


def test_num_helper():
    sys.path.insert(0, str(REPO / "hepmate" / "steps"))
    try:
        import smelli_run as sr
    finally:
        sys.path.pop(0)
    assert sr._num(1) == 1.0 and sr._num(float("nan")) is None and sr._num(float("inf")) is None
    assert sr._num("x") == "x"


def test_make_wc_shared_with_flavio():
    pytest.importorskip("wilson")
    from hepmate.steps import flavio_run as fr
    wc, info = fr.make_wc({"scale": 5000.0, "coefficients": {"cHl1[1, 2]": [1e-9, 2e-10], "cH[]": [1e-8, 0.0],
                                                             "Ye[1, 1]": [3e-6, 0.0]}})
    assert info["n_wcxf"] == 2 and info["unmapped"] == ["Ye[1, 1]"]
    assert wc.values["phi"] == 1e-8


def _fake(tmp_path):
    return fake_program(tmp_path / "fakepython", "#!/usr/bin/env python3\nimport sys, json, shutil\nc = json.load(open(sys.argv[2]))\n"
                    f"out = {OUT!r}\nout['settings'] = {{'include': c.get('include'), 'exclude': c.get('exclude'), "
                    "'fix_ckm': c['fix_ckm']}\njson.dump(out, open(sys.argv[3], 'w'))\n")


def _summary():
    return {"scale_GeV": 5000.0, "coefficients": {"cH[]": [4e-8, 0.0], "cHl1[1, 2]": [1e-9, 2e-10]}}


def test_smelli_command(tmp_path):
    from hepmate.workspace import init_workspace
    from hepmate.spec import load_model
    from hepmate.sarah_gen import model_name
    for n in ("SARAH", "SPheno"):
        (tmp_path / "src" / n).mkdir(parents=True)
    ws = tmp_path / "ws"
    init_workspace(ws, tmp_path / "src" / "SARAH", tmp_path / "src" / "SPheno", "wolframscript", False)
    env = dict(os.environ, PYTHONPATH=str(REPO))
    run = lambda *a: subprocess.run([sys.executable, "-m", "hepmate", *a], cwd=ws, env=env,
                                    capture_output=True, text=True, encoding="utf-8")
    assert run("init", str(ws), "--flavio-python", str(_fake(tmp_path))).returncode == 0
    name = model_name(load_model(SCOTO))
    assert run("smelli", str(SCOTO)).returncode == 2                     # no matchete results yet
    res = ws / "results" / name / "matchete"
    res.mkdir(parents=True)
    (res / "summary.json").write_text(json.dumps(_summary()), encoding="utf-8")
    r = run("smelli", str(SCOTO), "--include", "lfv", "--include", "ewpt", "--fix-ckm")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "global" in r.stdout and "lfv" in r.stdout and tr("indistinguishable from the SM") not in r.stdout   # -0.12 < -0.1
    assert tr("worse than the SM") in r.stdout and "BR(mu->egamma)" in r.stdout
    inp = json.loads((ws / "results" / name / "smelli" / "smelli_input.json").read_text(encoding="utf-8"))
    assert inp["include"] == ["likelihood_lfv.yaml", "likelihood_ewpt.yaml"] and inp["fix_ckm"] is True
    summ = json.loads((ws / "results" / name / "smelli" / "summary.json").read_text(encoding="utf-8"))
    assert summ["delta_log_likelihood"]["global"] == pytest.approx(-0.1235)
    j = run("smelli", str(SCOTO), "--json")
    out = json.loads(j.stdout)
    assert out["step"] == "smelli" and out["returncode"] == 0 and out["summary"]["n_wcxf"] == 282


def test_the_summary_says_what_the_pull_columns_mean():
    """17 Dec 2026: an agent read smelli's "pull SM" as the SM's own tension (R_mu "8.49 sigma in the SM"). The
    summary carries the meaning of each column of `observables` (smelli 2.4.3, GlobalLikelihoodPoint._obstable_tree:
    pull SM = sign * sqrt(-2 (ll - ll_sm)))."""
    from hepmate.steps import smelli_run
    cols = smelli_run.OBSERVABLE_COLUMNS
    assert {"theory", "experiment", "pull exp.", "pull SM"} <= set(cols)
    assert "not the SM's own pull" in cols["pull SM"]
