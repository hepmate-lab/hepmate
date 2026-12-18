"""``hepmate selftest``: re-run the validated Scotogenic case and compare with stored values.

Level *quick* needs no external program and writes nothing: it checks the model analysis, the
SARAH file generation and the reports. Level *full* also runs the validated chain
matchete -> dsixtools -> flavio inside the workspace (``results/SelfTestScotogenic``) and compares
with ``data/scotogenic_reference.json``. Steps whose program is not configured are skipped, not failed.
"""
import json
import subprocess
import sys
from pathlib import Path

import yaml
from . import resources
from .i18n import t as tr

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent                    # the folder that contains the package (working directory of the sub-commands)
EXAMPLE = resources.path("examples") / "scotogenic.yaml"     # checkout or installed package
REFERENCE = PKG / "data" / "scotogenic_reference.json"
TEST_NAME = "SelfTestScotogenic"


def _r(name, status, detail=""):
    """status: ok / fail / skip."""
    return {"name": name, "status": status, "detail": detail}


def close(value, ref, tol):
    return abs(value - ref) <= tol * abs(ref)


def compare_values(label, got, ref, tol):
    """One result per number (or per element of a list) against the reference."""
    got = got if isinstance(got, (list, tuple)) else [got]
    ref = ref if isinstance(ref, (list, tuple)) else [ref]
    if len(got) != len(ref):
        return _r(label, "fail", tr("{0} values, expected {1}", len(got), len(ref)))
    bad = [(g, r) for g, r in zip(got, ref) if not close(g, r, tol)]
    if bad:
        g, r = bad[0]
        return _r(label, "fail", tr("{0:.4g} versus {1:.4g} (difference {2:.1f} %, tolerance {3:g} %)", g, r, abs(g / r - 1) * 100, tol * 100))
    return _r(label, "ok", ", ".join(f"{g:.4g}" for g in got))


def quick(spec=None):
    """Checks that need no external program."""
    from . import load_model, run_all, render_markdown
    from .sarah_gen import render_model
    from .report_tex import render_paper_tex, render_tex
    out = []
    model = load_model(str(spec or EXAMPLE))
    res = run_all(model, 4)
    bad = [x for x in res["anomalies"] if not x["ok"]] + [t for t in res["declared"]["terms"] if not t["ok"]]
    out.append(_r(tr("anomalies and Lagrangian terms"), "fail" if bad else "ok",
                  tr("{0} problems", len(bad)) if bad else tr("no anomalies; terms consistent with the symmetries")))
    try:
        text = render_model(model)
        ok = "Model`Name" in text and "Gauge[[" in text
        out.append(_r(tr("SARAH model"), "ok" if ok else "fail", tr("{0} lines", len(text.splitlines()))))
    except Exception as e:                                     # noqa: BLE001 - report, don't crash
        out.append(_r(tr("SARAH model"), "fail", repr(e)))
    try:
        md = render_markdown(model, res, None)
        tex_p, tex = render_paper_tex(model, res), render_tex(model, res, None)
        ok = bool(md) and r"\mathcal{V}" in tex_p and r"\begin{document}" in tex
        out.append(_r(tr("reports (Markdown, LaTeX, paper)"), "ok" if ok else "fail"))
    except Exception as e:                                     # noqa: BLE001
        out.append(_r(tr("reports (Markdown, LaTeX, paper)"), "fail", repr(e)))
    try:
        from .extras import run_extras
        ex = run_extras(model, None, None, 1, ["neutrinos"], None)
        nd = ex.get("neutrino")
        one_loop = bool(nd) and nd.get("min_loops") == 1 and any(
            set(d.get("internal", [])) == {"N", "eta"} for d in nd.get("diagrams", []))
        out.append(_r(tr("one-loop neutrino mass"), "ok" if one_loop else "fail",
                      tr("diagram with N and η") if one_loop else tr("the scotogenic diagram was not found")))
    except Exception as e:                                     # noqa: BLE001
        out.append(_r(tr("one-loop neutrino mass"), "fail", repr(e)))
    return out


def _cli(args, cwd=ROOT, timeout=7200):
    return subprocess.run([sys.executable, "-m", "hepmate", *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout)


def _selftest_spec(ws):
    """Copy of the example with its own model name, so the user's results are never touched."""
    d = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    d.setdefault("sarah", {})["model_name"] = TEST_NAME
    folder = ws.results_dir / "_selftest"
    folder.mkdir(parents=True, exist_ok=True)
    spec = folder / "scotogenic.yaml"
    spec.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return spec


def _summary(ws, step):
    f = ws.results(TEST_NAME, step) / "summary.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


# programs of the chain that this test never runs (beta test, 7 Dec 2026: "selftest --full" said all correct while
# micrOMEGAs and HiggsTools failed in "hepmate all")
NOT_IN_FULL = ("SARAH", "SPheno", "micrOMEGAs", "MadGraph", "HiggsTools", "Z'-explorer", "Sym2Int")


def not_covered(level="quick", with_smelli=False):
    """Programs whose results this level of the selftest does not check."""
    eft = ["Matchete", "DsixTools", "flavio"] + ([] if with_smelli and level == "full" else ["smelli"])
    return list(NOT_IN_FULL) + (eft if level != "full" else [x for x in eft if x == "smelli"])


def full(ws, tol=0.03, runner=_cli, with_smelli=False, progress=None):
    """The validated chain, against the stored reference values. ``progress(step, folder)`` is called before each
    program starts (they take seconds to minutes each)."""
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    out = []
    if ws is None:
        return [_r(tr("full chain"), "skip", tr("a work folder is needed (workspace.yaml)"))]
    spec = _selftest_spec(ws)
    base = [str(spec), "--workspace", str(ws.root)]
    chain = (("matchete", ws.matchete, "Matchete"), ("dsixtools", ws.dsixtools, "DsixTools"),
             ("flavio", ws.flavio_python, "flavio"))
    if with_smelli:                       # about a minute more: off by default
        chain += (("smelli", ws.flavio_python, "flavio/smelli"),)
    ok_so_far = True
    for step, tool, label in chain:
        if not tool:
            out.append(_r(step, "skip", tr("{0} is not configured in the workspace", label)))
            ok_so_far = False
            continue
        if not ok_so_far:
            out.append(_r(step, "skip", tr("depends on an earlier step that was not run")))
            continue
        if progress:
            progress(step, ws.results(TEST_NAME, step))
        # flavio with wilson: the stored reference values were computed so (the default runner is DsixTools since
        # 9 Dec 2026; the DsixTools step of the chain is checked on its own)
        p = runner([step, *base] + (["--runner", "wilson"] if step == "flavio" else []))
        s = _summary(ws, step)
        if p.returncode != 0 or s is None:
            msg = (p.stderr or p.stdout or "").strip().splitlines()
            out.append(_r(step, "fail", tr("code {0}: {1}", p.returncode, msg[-1] if msg else tr('no output'))))
            ok_so_far = False
            continue
        if step == "matchete":
            out.append(compare_values(tr("matchete: Weinberg m_ν (eV)"), s.get("weinberg_singular_eV", []),
                                      ref["matchete"]["weinberg_singular_eV"], tol))
        elif step == "dsixtools":
            for key, lab in (("mnu_uv_eV", tr("m_ν at the UV scale (eV)")), ("mnu_ew_eV", tr("m_ν at M_Z after the running (eV)")),
                             ("br_mu_e_gamma", "BR(μ→eγ)")):
                out.append(compare_values(f"dsixtools: {lab}", s.get(key, []), ref["dsixtools"][key], tol))
        elif step == "smelli":
            for key, r in ref["smelli"]["delta_log_likelihood"].items():
                got = s.get("delta_log_likelihood", {}).get(key)
                lab = f"smelli: Δ log L {ss_short(key)}"
                out.append(_r(lab, "fail", tr("not computed")) if got is None else compare_values(lab, got, r, tol))
        else:
            vals = s.get("values", {})
            for obs, r in ref["flavio"].items():
                if obs in vals:
                    out.append(compare_values(f"flavio: {obs}", vals[obs], r, tol))
                else:
                    out.append(_r(tr("flavio: {0}", obs), "fail", tr("not computed")))
    return out


def ss_short(sector):
    from .steps.smelli_step import short
    return short(sector.replace(".yaml", ""))


def run(ws=None, level="quick", tol=0.03, spec=None, with_smelli=False, progress=None):
    results = quick(spec)
    if level == "full":
        results += full(ws, tol, with_smelli=with_smelli, progress=progress)
    return results


def worst(results):
    return 1 if any(r["status"] == "fail" for r in results) else 0
