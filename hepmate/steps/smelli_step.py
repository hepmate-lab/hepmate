"""smelli step: helpers to read and present the output of smelli_run.py (no smelli import here)."""
import re

from ..i18n import t as tr


def likelihood_file(name):
    """'lfv', 'likelihood_lfv' or 'likelihood_lfv.yaml' -> 'likelihood_lfv.yaml' (fast likelihoods keep
    their 'fast_likelihood_' prefix)."""
    n = name.strip()
    if n.endswith(".yaml"):
        return n
    if n.startswith(("likelihood_", "fast_likelihood_")):
        return n + ".yaml"
    return f"likelihood_{n}.yaml"


def short(sector):
    """Name of a smelli sector without its prefix: 'likelihood_lfv' -> 'lfv'."""
    sector = sector[:-5] if sector.endswith(".yaml") else sector
    return re.sub(r"^(fast_)?likelihood_", lambda m: "fast:" if m.group(1) else "", sector)


def sector_rows(res):
    """[(sector, ΔlogL, Δχ², number of observables)] sorted by ΔlogL (most disfavoured first); the global
    row comes first."""
    dll, d2 = res["delta_log_likelihood"], res["delta_chi2"]
    nobs = res.get("n_observables", {})
    rows = [(k, dll[k], d2[k], nobs.get(k)) for k in dll if k != "global"]
    rows.sort(key=lambda r: r[1])
    if "global" in dll:
        # smelli's own count has a "global" entry (the total): adding all the values would count everything twice
        total = nobs["global"] if "global" in nobs else sum(v for k, v in nobs.items() if k != "global")
        rows.insert(0, ("global", dll["global"], d2["global"], total or None))
    return rows


def verdict(delta_loglike, tol=0.1):
    """Plain-language reading of the global ΔlogL (model minus SM)."""
    if delta_loglike < -tol:
        return tr("worse than the SM")
    if delta_loglike > tol:
        return tr("better than the SM")
    return tr("indistinguishable from the SM")
