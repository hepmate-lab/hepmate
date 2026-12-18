"""Per-command summaries of the results that the assistant reads.

The JSON of a HEPmate command is complete but long, and its lists are easy to miscount or misread for a language
model (a small local model did both with the checks). For the commands listed here the tool gives the model a
summary written by HEPmate's own code instead of the shrunk raw JSON; the complete output stays in the job folder
(``full_output``) for details that the summary leaves out.
"""

NOTE = ("summary written by HEPmate's code from the complete result: quote it as it is; do not recount, "
        "recompute or re-expand it. The complete JSON is in full_output, for a detail that is not here.")


def _check(d):
    if not isinstance(d, dict) or not isinstance(d.get("summary"), list):
        return None
    mark = {"ok": "✓", "fail": "✗", "warning": "⚠", "info": "·"}
    rows = [f"{mark.get(r.get('status'), '·')} {r.get('check')}: {r.get('result')}" for r in d["summary"]]
    bad = [r["check"] for r in d["summary"] if r.get("status") == "fail"]
    warn = [r["check"] for r in d["summary"] if r.get("status") == "warning"]
    verdict = ("checks failed: " + ", ".join(bad)) if bad else \
              ("all checks pass" + (", with warnings in: " + ", ".join(warn) if warn else ""))
    out = {"model": d.get("model"), "verdict": verdict, "summary": rows}
    if d.get("report_details"):
        out["details"] = d["report_details"]
    out["about"] = NOTE
    return out


def _g(x, fmt):
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        return str(x)
    if fmt == ".4g" and x and not 1e-2 <= abs(x) < 1e5:       # small and large numbers always as 4.01e-04
        m, e = f"{x:.3e}".split("e")
        return (m.rstrip("0").rstrip(".") if "." in m else m) + "e" + e
    return format(x, fmt)


def _step(d, name):
    """The output of a step run with --json: {step, returncode, results, summary}. None if there is no summary of
    this run (then the generic compaction shows what there is)."""
    if not isinstance(d, dict) or d.get("step") != name or not isinstance(d.get("summary"), dict):
        return None
    return d["summary"]


def _spheno(d):
    s = _step(d, "spheno")
    if s is None or "ok" not in s:                       # an old summary.json without the fields below
        return None
    out = {"model": s.get("model"), "point": s.get("point"),
           "verdict": "SPheno ran" if s.get("ok") else "SPheno failed: no spectrum"}
    if not s.get("ok"):
        out["tail"] = s.get("tail", [])
    else:
        out["masses_GeV"] = [f"{m['name']} ({m['pdg']}): {_g(m['mass'], '.6g')}" for m in s.get("masses", [])]
        if s.get("lfv"):
            out["lfv"] = [f"{k} = {_g(v, '.4g')}" for k, v in s["lfv"].items()]
            out["note_lfv"] = ("SPheno's BR(l->3l) is not reliable for now (spheno.lto3l in "
                               "docs/known-limitations.md); the radiative modes and CR are")
        if s.get("mass_splittings"):
            out["mass_splittings"] = [f"{m['name']} ({m['pdg']}): {_g(m['set'], '.6g')} GeV, imposed "
                                      f"(SPheno: {_g(m['spheno'], '.6g')})" for m in s["mass_splittings"]]
        if s.get("warnings"):
            out["spheno_warnings"] = s["warnings"]
        ckm = s.get("ckm") or {}
        if ckm.get("status") == "off":                   # hepmate.ckm: vector-like quarks
            out["ckm_warning"] = ("CKM matrix from UULMIX and UDLMIX far from the SM: "
                                  + ", ".join(f"|{n}| = {_g(v, '.3g')} (SM {_g(r, '.3g')})" for n, v, r in ckm.get("worst", [])[:2])
                                  + ". The quarks of this point are not the observed ones")
    out["files"] = {"spectrum": s.get("spectrum"), "input": s.get("input")}
    out["about"] = NOTE
    return out


def _micromegas(d):
    s = _step(d, "micromegas")
    if s is None:
        return None
    ok = s.get("ok", s.get("omega") is not None)
    out = {"model": s.get("model"), "verdict": "micrOMEGAs ran" if ok else "micrOMEGAs failed"}
    if s.get("omega") is not None:
        out["relic_density"] = f"Omega h^2 = {_g(s['omega'], '.4g')} (x_f = {_g(s.get('xf'), '.4g')})"
    cdm = s.get("cdm")
    if cdm:
        out["dark_matter"] = f"{cdm[0]}, mass {_g(cdm[1], '.6g')} GeV"
    if s.get("odd_masses"):
        out["odd_masses_GeV"] = [f"{k}: {_g(v, '.6g')}" for k, v in s["odd_masses"].items()]
    ch = s.get("channels") or []
    if ch:
        out["annihilation_channels"] = [f"{_g(c[0], 'g')}% {' '.join(c[1])} -> {' '.join(c[2])}" for c in ch[:6]] \
            + ([f"... and {len(ch) - 6} more"] if len(ch) > 6 else [])
    for nuc, v in (s.get("sigma") or {}).items():
        out.setdefault("direct_detection_pb", []).append(
            f"{nuc}: SI {_g(v.get('SI'), '.4g')}, SD {_g(v.get('SD'), '.4g')}")
    if s.get("events"):
        out["events"] = [f"{k}: {_g(v, '.4g')}" for k, v in s["events"].items()]
    out["files"] = {"spectrum": s.get("spectrum")}
    out["about"] = NOTE
    return out


def _status(d):
    if not isinstance(d, dict) or not isinstance(d.get("rows"), list):
        return None
    mark = {"ok": "✓", "outdated": "⚠", "failed": "✗", "missing": "–", "unrecorded": "?", "unavailable": "·"}
    rows, n = [], {}
    for r in d["rows"]:
        st = r.get("state")
        n[st] = n.get(st, 0) + 1
        line = f"{mark.get(st, '·')} {r.get('stage')}" + (f" [{r['point']}]" if r.get("point") else "") + \
            f": {r.get('state_text', st)}"
        why = list(r.get("reasons") or []) + list(r.get("notes") or [])
        if why:
            line += " (" + "; ".join(why) + ")"
        if st != "ok" and r.get("command"):
            line += f" -> {r['command']}"
        rows.append(line)
    verdict = (f"{n.get('ok', 0)} up to date, {n.get('outdated', 0)} outdated, {n.get('failed', 0)} failed, "
               f"{n.get('missing', 0)} not run, {n.get('unrecorded', 0)} without a record")
    return {"model": d.get("model"), "spec": d.get("spec"), "eft_point": d.get("eft_point"), "verdict": verdict,
            "summary": rows, "about": NOTE + " A stage is outdated when a part of the YAML it uses, or a stage it "
            "depends on, changed after it ran; the command after -> brings it up to date (run them in order)."}


def _sym2int(d):
    s = _step(d, "sym2int")
    if s is None or "ok" not in s:
        return None
    if not s.get("ok"):
        return {"model": s.get("model"), "verdict": "Sym2Int failed", "tail": s.get("tail", []), "about": NOTE}
    c = s.get("comparison") or {}
    cd = s.get("check_dim", min(s.get("max_dim") or 4, 4))
    if c.get("agrees"):
        verdict = (f"Sym2Int agrees with the checks: the same {c.get('n_types')} operator types up to dimension "
                   f"{cd} and the same number of independent contractions")
    else:
        verdict = (f"Sym2Int DIFFERS from the checks up to dimension {cd}: {c.get('n_types')} operator types in "
                   f"Sym2Int, {c.get('n_types_check')} in the checks")
    out = {"model": s.get("model"), "max_dim": s.get("max_dim"), "verdict": verdict,
           "versions": s.get("versions")}
    for k in ("only_sym2int", "only_check", "count_differs"):
        if c.get(k):
            out[k] = c[k]
    m = s.get("missing") or {}
    out["allowed_but_not_in_the_lagrangian"] = [f"{x['operator']} (d = {x['dim']})" for x in m.get("missing", [])] + \
        [f"{x['operator']}: {x['declared']} terms for {x['contractions']} contractions" for x in m.get("fewer", [])]
    out["per_dimension"] = [f"d = {k}: {v['types']} types, {v['real_parameters']} real parameters"
                            + (f"; {v['types_D_F']} with derivatives or field strengths" if v.get("types_D_F") else "")
                            for k, v in (s.get("statistics") or {}).items()]
    if s.get("globals_filtered"):
        out["global_symmetries"] = (f"{', '.join(s['globals_filtered'])} applied by HEPmate: "
                                    f"{s.get('n_removed_by_globals', 0)} operator types removed")
    high = [o for o in s.get("operators") or [] if o.get("allowed") and (o.get("dim") or 0) > cd]
    if high:
        out["operators_above_dimension_4"] = (f"{len(high)} operator types of dimension {cd + 1} to "
                                              f"{s.get('max_dim')}, listed (not compared with anything) in "
                                              "operators.md and in summary.operators")
    out["files"] = {"operators": "operators.md in the results folder (every operator, with its count)"}
    out["about"] = NOTE + (" Real parameters are counted before field redefinitions; an operator and its hermitian "
                           "conjugate count once.")
    return out


SUMMARIZERS = {"check": _check, "spheno": _spheno, "micromegas": _micromegas, "status": _status,
               "sym2int": _sym2int}


def _limitations(parsed):
    """The known limitations of the programs met by a run (``limitations`` of summary.json, or of the output of
    check and status; hepmate.limitations) as lines "[id] message: detail"."""
    if not isinstance(parsed, dict):
        return []
    s = parsed.get("summary") if isinstance(parsed.get("summary"), dict) else {}
    lst = s.get("limitations") or parsed.get("limitations") or []
    return [f"[{e.get('id')}] {e.get('message')}" + (f": {e['detail']}" if e.get("detail") else "")
            for e in lst if isinstance(e, dict)]


def summarize(command, parsed):
    """The summary of a command's JSON output, or None when there is none (the generic compaction is used).
    The known limitations of the programs met by the run are always added (``limitations``)."""
    f = SUMMARIZERS.get(command)
    try:
        out = f(parsed) if f else None
    except Exception:                     # a summary must never hide the result: fall back to the raw JSON
        return None
    lims = _limitations(parsed)
    if isinstance(out, dict) and lims:
        out["limitations"] = lims
        out["note_limitations"] = ("known limitations of the programs (docs/known-limitations.md): tell the user "
                                   "every one of them, with its identifier")
    return out
