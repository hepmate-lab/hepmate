"""Standalone script run with the Python that has HiggsTools (like flavio_run.py, it must not import hepmate).

    python3 higgstools_run.py input.json output.json

Input (JSON): ``hbdataset`` and ``hsdataset`` (folders of the HiggsBounds and HiggsSignals datasets),
``hb5_dir`` (the HiggsBounds-5 data files that SPheno writes with SPHENOINPUT 76 = 2), ``neutral`` and
``charged`` (ids of the scalars in the order of those files, as strings, e.g. ["25"]), ``mass_unc`` (theoretical
uncertainty of the neutral masses in GeV, ``dm_ID`` of HiggsTools), ``sm_mass`` (mass of the SM reference of the
HiggsSignals chi2, GeV) and ``top`` (number of measurements listed).

What it does, and why (probe of 1 Dec 2026 with HiggsTools 1.3 and SARAH-SPheno spectra of the Scotogenic model):
  * reads the data files with ``Higgs.tools.Input.readHB5Datafiles`` (SPheno writes the SLHA blocks that
    ``readHB5SLHA`` needs only for models with several neutral scalars);
  * sets the h Z gamma effective coupling to the SM value 1 where SPheno wrote 0 (SPheno does not compute it), and
    reports it as a note;
  * builds the predictions with ``calcggH=False, calcHgamgam=False``: by default HiggsTools recomputes the gg and
    gamma gamma couplings from the tree-level ones and drops SPheno's, which contain the loops of new particles;
  * sets BR(h -> invisible) from ``invisible_br`` (computed by HEPmate from SPheno's DECAY blocks: SPheno's
    BR_H_NP.dat has 0 there), so that the limits on invisible decays apply, and reads it back;
  * HiggsBounds: allowed at 95 % C.L., and per particle the most sensitive limit (observed and expected ratio);
  * HiggsSignals: chi2 of the point, of an SM-like scalar at ``sm_mass`` with the same theoretical mass uncertainty
    (``mass_unc``) as the point, their difference, and the measurements whose chi2 changes most. Without the same
    uncertainty, the reference paid the Higgs-mass measurement of the dataset (125.25 +- 0.17 GeV in HS dataset v1.1:
    0.886 at 125.09 GeV) while every point inside the window paid nothing (16 Dec 2026). The reference is computed
    once per value of ``mass_unc`` and kept.
"""
import json
import math
import re
import sys
import time


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _version():
    try:
        from importlib.metadata import version, PackageNotFoundError
    except ImportError:                                  # Python < 3.8
        return "unknown"
    for dist in ("Higgs", "higgstools", "HiggsTools"):
        try:
            return version(dist)
        except PackageNotFoundError:
            continue
    return "unknown"


def _set_mass_unc(h, unc):
    """Set the theoretical mass uncertainty of a particle of HiggsPredictions (``setMassUnc`` in HiggsTools 1.3, as
    ``dm_ID`` of ``predictionsFromDict``). Returns True when it was set."""
    for fn in ("setMassUnc", "setMassUncertainty"):
        f = getattr(h, fn, None)
        if callable(f):
            f(float(unc))
            return True
    return False


def _sm_prediction(HP, mass, mass_unc=None):
    """An SM-like scalar at ``mass`` with the theoretical mass uncertainty ``mass_unc`` (GeV; None or 0: none).
    Returns (predictions, whether the uncertainty could be set)."""
    pred = HP.Predictions()
    try:
        part = HP.BsmParticle("h", HP.ECharge.neutral, HP.CP.even)
    except (AttributeError, TypeError):
        part = HP.BsmParticle("h", "neutral", "even")
    h = pred.addParticle(part)
    h.setMass(mass)
    ok = True
    if mass_unc:
        ok = _set_mass_unc(h, mass_unc)
    cpl = HP.smLikeEffCouplings
    HP.effectiveCouplingInput(h, cpl() if callable(cpl) else cpl)
    return pred, ok


def _sm_reference(state, mass_unc):
    """The SM reference for this mass uncertainty, computed once per value: {"pred", "chi2", "unc_set"}."""
    key = round(float(mass_unc or 0.0), 9)
    cache = state.setdefault("sm_refs", {})
    if key not in cache:
        pred, ok = _sm_prediction(state["HP"], state["sm_mass"], key)
        cache[key] = {"pred": pred, "chi2": float(state["signals"](pred)), "unc_set": ok}
    return cache[key]


def _dataset_measurements(folder):
    """{id: {"reference", "cite_key", "mass"}} from the JSON files of the HiggsSignals dataset; ``mass`` is true for
    a measurement of the Higgs mass (a sub-measurement with ``obsMass``), which has no arXiv reference in HS dataset
    v1.1 (PDG combination). Empty when the files cannot be read."""
    import os
    out = {}
    if not folder or not os.path.isdir(folder):
        return out
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    d = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or "id" not in d:
                continue
            subs = d.get("subMeasurements") if isinstance(d.get("subMeasurements"), dict) else {}
            mass = any(isinstance(v, dict) and "obsMass" in v for v in subs.values())
            try:
                key = int(d["id"])
            except (TypeError, ValueError):
                continue
            out[key] = {"reference": str(d.get("reference") or ""), "cite_key": str(d.get("citeKey") or ""),
                        "mass": mass}
    return out


def session_open(cfg):
    """The expensive part, once per process: the datasets and the SM reference."""
    import Higgs.predictions as HP
    import Higgs.bounds as HB
    import Higgs.signals as HS
    import Higgs.tools.Input as hinput
    t0 = time.time()
    bounds = HB.Bounds(cfg["hbdataset"])
    signals = HS.Signals(cfg["hsdataset"])
    sm_mass = float(cfg.get("sm_mass", 125.09))
    state = {"HP": HP, "hinput": hinput, "bounds": bounds, "signals": signals, "sm_mass": sm_mass,
             "init_seconds": None, "version": _version(),
             "measurements_info": _dataset_measurements(cfg.get("hsdataset"))}
    _sm_reference(state, cfg.get("mass_unc"))           # the one in use (a session gets it with its first point)
    state["init_seconds"] = time.time() - t0
    try:
        state["n_limits"] = len(bounds.limits())
    except Exception:                                    # optional
        state["n_limits"] = None
    try:
        state["n_observables"] = int(signals.observableCount())
    except Exception:
        state["n_observables"] = None
    return state


def _limit(applied):
    d = {"obs_ratio": _num(applied.obsRatio()), "exp_ratio": _num(applied.expRatio())}
    try:
        lim = applied.limit()
        for key, fn in (("reference", "reference"), ("process", "processDesc"), ("extent", "extentDesc"),
                        ("experiment", "experiment"), ("collider", "collider"), ("cite_key", "citeKey")):
            try:
                d[key] = str(getattr(lim, fn)())
            except Exception:
                pass
    except Exception:
        pass
    try:
        d["particles"] = [str(p) for p in applied.contributingParticles()]
    except Exception:
        pass
    return d


def _call(obj, fn):
    try:
        v = getattr(obj, fn)()
    except Exception:
        return None
    return v if v not in (None, "") else None


def _measurement_name(meas, info=None):
    """A readable name: the arXiv reference, else the cite key, else the id; ``Higgs mass (...)`` for the measurement
    of the mass (it has no reference in HS dataset v1.1, and its name came out empty before 16 Dec 2026)."""
    ident = _call(meas, "id")
    d = {}
    try:
        d = (info or {}).get(int(ident), {}) if ident is not None else {}
    except (TypeError, ValueError):
        d = {}
    name = _call(meas, "reference") or d.get("reference") or _call(meas, "citeKey") or d.get("cite_key")
    if not name:
        name = f"id {ident}" if ident is not None else "?"
    return f"Higgs mass ({name})" if d.get("mass") else str(name)


def _fill_charged(prefix, neutral, charged):
    """SARAH's SPheno writes no cross sections of charged scalars (LEP pair production, LHC production), and
    readHB5Datafiles needs them as soon as there is one (12 Dec 2026, 2HDM: FileNotFoundError). The missing files are
    written with zeros: no limit from the direct production of the charged scalars (those from top decays, BR_t.dat,
    and from the decays of the neutral ones stay). Returns the names of the files written."""
    import os
    if not charged:
        return []
    nc, nn = len(charged), len(neutral)
    need = {"LEP_HpHm_CS_ratios": nc, "LHC8_Hplus_hadCS": 9 * nc + nc * nn, "LHC13_Hplus_hadCS": 9 * nc + nc * nn}
    idx = "1"
    try:
        with open(prefix + "MHplus_GammaTot.dat") as f:
            for line in f:
                if line.strip() and not line.lstrip().startswith("#"):
                    idx = line.split()[0]
                    break
    except OSError:
        pass
    made = []
    for name, ncol in need.items():
        path = prefix + name + ".dat"
        if not os.path.exists(path):
            with open(path, "w") as f:
                f.write(" ".join([idx] + ["0"] * ncol) + "\n")
            made.append(name)
    return made


def _set_invisible(row, inv, notes):
    """Put BR(id -> invisible) into the row of readHB5Datafiles: in its invisible column when there is one (any key
    br_<id>_...inv...), else as br_<id>_directInv. Returns {id: key used}."""
    used = {}
    for i, val in (inv or {}).items():
        val = _num(val)
        if not val:
            continue
        keys = [k for k in row if re.fullmatch(rf"br_{re.escape(str(i))}_\w*inv\w*", str(k), re.IGNORECASE)]
        key = keys[0] if keys else f"br_{i}_directInv"
        if val > (_num(row.get(key)) or 0.0):
            row[key] = val
            notes.append(f"invisible_br:{i}:{val:.3g}")
            used[str(i)] = key
    return used


def _invisible_read_back(HP, pred, used, notes):
    """Check that HiggsTools took the invisible BRs (``br`` of the particle for the invisible decay)."""
    for i in used:
        got = None
        try:
            p = pred.particle(str(i))
            dec = getattr(getattr(HP, "Decay", None), "directInv", None)
            for arg in ([dec] if dec is not None else []) + ["directInv"]:
                try:
                    got = _num(p.br(arg))
                    break
                except Exception:
                    continue
        except Exception:
            got = None
        if not got:
            notes.append(f"invisible_br_unverified:{i}")


def session_point(state, req):
    """One point: the data files of ``req["hb5_dir"]`` through HiggsBounds and HiggsSignals."""
    HP, hinput = state["HP"], state["hinput"]
    neutral = [str(i) for i in req.get("neutral", [])]
    charged = [str(i) for i in req.get("charged", [])]
    prefix = req["hb5_dir"].rstrip("/") + "/"
    filled = _fill_charged(prefix, neutral, charged)
    df = hinput.readHB5Datafiles(prefix, neutral, charged)
    row = dict(df.iloc[0].to_dict())
    notes = ["charged_no_production:" + ",".join(charged)] if filled else []
    for i in neutral:
        for k in [k for k in row if re.fullmatch(rf"effc_{re.escape(i)}_Z_?gam(ma)?", str(k), re.IGNORECASE)]:
            if not _num(row[k]):
                row[k] = 1.0
                notes.append(f"zgamma_sm:{i}")
        if req.get("mass_unc") is not None and not _num(row.get(f"dm_{i}")):
            row[f"dm_{i}"] = float(req["mass_unc"])
    used = _set_invisible(row, req.get("invisible_br"), notes)
    pred = hinput.predictionsFromDict(row, neutral, charged, [], calcggH=False, calcHgamgam=False)
    _invisible_read_back(HP, pred, used, notes)

    hb = state["bounds"](pred)
    selected = {}
    try:
        sel = hb.selectedLimits
        for key, applied in (sel.items() if hasattr(sel, "items") else enumerate(sel)):
            selected[str(key)] = _limit(applied)
    except Exception as e:
        selected = {"error": f"{type(e).__name__}: {e}"[:200]}
    applied_top = []
    try:
        for applied in list(hb.appliedLimits)[:5]:
            applied_top.append(_limit(applied))
    except Exception:
        pass
    ratios = [v["obs_ratio"] for v in selected.values() if isinstance(v, dict) and v.get("obs_ratio") is not None]

    chi2 = float(state["signals"](pred))
    sm = _sm_reference(state, req.get("mass_unc"))
    if req.get("mass_unc") and not sm["unc_set"]:
        notes.append("sm_reference_without_mass_unc")
    top = int(req.get("top", 8))
    best = None
    for v in selected.values():
        if isinstance(v, dict) and v.get("obs_ratio") is not None and (best is None or v["obs_ratio"] > best["obs_ratio"]):
            best = v
    if req.get("brief"):                     # a point of a scan, a fit or a profile: only what goes in the row
        return {"ok": True, "hb_allowed": bool(hb.allowed), "hb_max_obs_ratio": best["obs_ratio"] if best else None,
                "hb_channel": (" ".join(x for x in (best.get("process"), best.get("reference")) if x) or None)
                if best else None,
                "hs_chi2": chi2, "hs_chi2_sm": sm["chi2"], "hs_delta_chi2": chi2 - sm["chi2"],
                "notes": notes, "versions": {"higgstools": state["version"]}}
    contributions = []
    try:
        for meas in state["signals"].measurements():
            try:
                cm, cs = float(meas(pred)), float(meas(sm["pred"]))
            except Exception:
                continue
            contributions.append({"measurement": _measurement_name(meas, state.get("measurements_info")),
                                  "chi2": cm, "chi2_sm": cs, "delta": cm - cs})
        contributions.sort(key=lambda r: -abs(r["delta"]))
    except Exception:
        contributions = []
    del best

    inputs = {}
    for k, v in sorted(row.items()):
        fv = _num(v)
        if fv is not None and fv != 0.0 and abs(fv) > 1e-12 and re.match(r"(m|dm|w|CP|effc|br)_", str(k)):
            inputs[str(k)] = fv
    return {"ok": True, "hb_allowed": bool(hb.allowed), "hb_max_obs_ratio": max(ratios) if ratios else None,
            "hb_selected": selected, "hb_applied_top": applied_top,
            "hs_chi2": chi2, "hs_chi2_sm": sm["chi2"], "hs_delta_chi2": chi2 - sm["chi2"],
            "hs_n_observables": state["n_observables"], "hs_top": contributions[:top],
            "sm_mass": state["sm_mass"], "mass_unc": req.get("mass_unc"), "neutral": neutral, "charged": charged,
            "inputs": inputs, "notes": notes,
            "versions": {"higgstools": state["version"], "hbdataset": req.get("hbdataset_version"),
                         "hsdataset": req.get("hsdataset_version")},
            "n_limits": state["n_limits"], "seconds": {"init": round(state["init_seconds"], 2)}}


def main(inp, outp):
    cfg = json.load(open(inp, encoding="utf-8"))
    t0 = time.time()
    try:
        state = session_open(cfg)
        out = session_point(state, cfg)
    except Exception as e:
        import traceback
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400], "traceback": traceback.format_exc()[-2000:]}
    out.setdefault("seconds", {})["total"] = round(time.time() - t0, 2)
    with open(outp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
