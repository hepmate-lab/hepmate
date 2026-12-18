"""Run all the additional analyses, each protected so that one failure does not stop the others."""
import traceback
from .i18n import t as tr


def _safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception as e:                                   # noqa: BLE001 - report, do not crash
        return {"available": False, "error": f"{type(e).__name__}: {e}",
                "trace": traceback.format_exc(limit=2)}


GROUPS = {   # short name -> result keys
    "symmetries": ["residual"],
    "LB": ["lepton_baryon", "higher_dim"],
    "neutrinos": ["neutrino"],
    "potential": ["bfb", "unitarity"],
    "rho": ["rho"],
    "discrete": ["discrete_anomalies", "pq"],
    "rge": ["rge"],
}
ALIASES = {"simetrias": "symmetries", "potencial": "potential", "discretas": "discrete"}   # names before 28 Nov 2026


def selected_keys(only=None, skip=None):
    only = [ALIASES.get(n, n) for n in only] if only else only
    skip = [ALIASES.get(n, n) for n in skip] if skip else skip
    names = list(GROUPS) if not only else only
    bad = [n for n in list(names) + list(skip or []) if n not in GROUPS]
    if bad:
        raise ValueError(tr("Unknown analysis(es): {0}. Options: {1}", ', '.join(bad), ', '.join(GROUPS)))
    keys = [k for n in names if n not in (skip or []) for k in GROUPS[n]]
    return set(keys)


def run_extras(model, values=None, threshold=None, neutrino_loops=2, only=None, skip=None):
    from .analysis import (residual_symmetries, lepton_baryon, higher_dim_operators, rho_parameter,
                           discrete_anomalies, pq_coefficients, sm_fields)
    from .neutrino import find_neutrino_mass_diagrams
    from .potential import bounded_from_below, unitarity
    from .rge import running, MZ
    keys = selected_keys(only, skip)
    tasks = {
        "residual": lambda: residual_symmetries(model),
        "lepton_baryon": lambda: lepton_baryon(model),
        "higher_dim": lambda: higher_dim_operators(model),
        "neutrino": lambda: find_neutrino_mass_diagrams(model, max_loops=neutrino_loops),
        "rho": lambda: rho_parameter(model),
        "discrete_anomalies": lambda: discrete_anomalies(model),
        "pq": lambda: pq_coefficients(model),
        "bfb": lambda: bounded_from_below(model, values),
        "unitarity": lambda: unitarity(model, values),
        "rge": lambda: running(model, values, threshold or MZ),
    }
    out = {"sm_fields": _safe(sm_fields, model)}
    for k, fn in tasks.items():
        if k in keys:
            out[k] = _safe(fn)
    return out
