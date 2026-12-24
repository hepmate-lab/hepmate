"""Search for diagrams that generate Majorana neutrino masses.

A diagram is built by contracting fields of the declared interaction vertices (terms of
the Lagrangian and their hermitian conjugates). The uncontracted legs must be exactly two
lepton doublets L (as L, not L-dagger) plus any number of fields with a VEV (VEV
insertions). Propagators join a field with its conjugate (or a real field with itself);
off-diagonal two-point terms (Majorana masses like N N, Dirac masses of vector-like pairs)
are mass-insertion vertices. The loop order is the number of contractions that close a
cycle. Gauge-boson exchange is not included.

Gauge-index contractions and possible cancellations are not checked: a diagram found here
means the symmetries allow it with the declared couplings, not that it is non-zero.
"""
import time

from .checks import canon


def _vertices(model):
    out = []
    for t in model.declared:
        legs = tuple(t["fields"])
        if len(legs) == 2 and legs[0][0] == legs[1][0] and legs[0][1] != legs[1][1]:
            continue                                     # diagonal mass term: inside the propagator
        out.append((t["coupling"], legs))
        if canon(model, list(legs))[1]:                  # add the hermitian conjugate
            hc = tuple((n, (not c) if not model.fields[n].real else c) for n, c in legs)
            out.append((t["coupling"] + "*", hc))
    return out


def _partner(model, leg):
    n, c = leg
    return (n, c) if model.fields[n].real else (n, not c)


def find_neutrino_mass_diagrams(model, max_loops=2, max_vertices=8, time_limit=20.0, max_results=6):
    from .analysis import sm_fields, lepton_baryon, zero_vev
    sm = sm_fields(model)
    if "L" not in sm:
        return {"available": False, "reason": "the SM lepton doublet could not be identified"}
    lb = lepton_baryon(model)["L"]
    broken_by_vev = lb.get("broken_by_vev") or []
    # L conserved by the Lagrangian but broken by a VEV (gauged B-L, a singlet Majoron) does not forbid the mass
    if lb.get("conserved") and not broken_by_vev:
        return {"available": True, "lepton_number_conserved": True, "min_loops": None, "diagrams": [],
                "complete": True}
    Lf = sm["L"]
    ext_L = (Lf, False)
    # a VEV set to 0 in parameters: (a second doublet in the Higgs basis, examples/zee.yaml) is no insertion: with it
    # the Zee model got a "tree-level" mass (12 Dec 2026)
    vev = {f.name for f in model.fields.values() if "vev" in f.sarah and not zero_vev(model, f)}
    V = _vertices(model)
    by_leg = {}
    for vi, (_, legs) in enumerate(V):
        for li, leg in enumerate(legs):
            by_leg.setdefault(leg, []).append((vi, li))

    t0 = time.time()
    found = {}
    seen = set()
    complete = [True]

    # state: verts (tuple of vertex ids), legs (tuple of (vpos, leg, status)), status 0 open 1 contracted 2 external
    def key(verts, legs, nL, loops):
        open_legs = tuple(sorted(l for _, l, s in legs if s == 0))
        return (tuple(sorted(verts)), open_legs, nL, loops)

    def dfs(verts, legs, nL, loops, internal):
        if time.time() - t0 > time_limit:
            complete[0] = False
            return
        k = key(verts, legs, nL, loops)
        if k in seen:
            return
        seen.add(k)
        opened = [i for i, (_, _, s) in enumerate(legs) if s == 0]
        if not opened:
            if nL == 2:
                sig = (loops, tuple(sorted(V[v][0] for v in verts)), tuple(sorted(set(internal))))
                found.setdefault(loops, set()).add(sig)
            return
        i = opened[0]
        vpos, leg, _ = legs[i]
        # (a) external L
        if leg == ext_L and nL < 2:
            nl = list(legs); nl[i] = (vpos, leg, 2)
            dfs(verts, tuple(nl), nL + 1, loops, internal)
        # (b) VEV insertion
        if leg[0] in vev:
            nl = list(legs); nl[i] = (vpos, leg, 2)
            dfs(verts, tuple(nl), nL, loops, internal)
        partner = _partner(model, leg)
        # (c) contract with an open leg of another vertex already in the diagram (closes a loop)
        if loops < max_loops:
            for j in opened[1:]:
                vpos2, leg2, _ = legs[j]
                if vpos2 != vpos and leg2 == partner:
                    nl = list(legs); nl[i] = (vpos, leg, 1); nl[j] = (vpos2, leg2, 1)
                    dfs(verts, tuple(nl), nL, loops + 1, internal + [leg[0]])
        # (d) attach a new vertex through one of its legs
        if len(verts) < max_vertices:
            for vi, li in by_leg.get(partner, []):
                newpos = len(verts)
                nl = list(legs); nl[i] = (vpos, leg, 1)
                for lj, l2 in enumerate(V[vi][1]):
                    nl.append((newpos, l2, 1 if lj == li else 0))
                dfs(verts + (vi,), tuple(nl), nL, loops, internal + [leg[0]])

    for vi, (_, legs) in enumerate(V):
        for li, leg in enumerate(legs):
            if leg == ext_L:
                start = tuple((0, l, 2 if j == li else 0) for j, l in enumerate(legs))
                dfs((vi,), start, 1, 0, [])
                break
    if not found:
        return {"available": True, "lepton_number_conserved": False, "broken_by_vev": broken_by_vev,
                "min_loops": None, "diagrams": [], "complete": complete[0], "max_loops": max_loops}
    lmin = min(found)
    # minimal diagrams: for each set of couplings keep the one with fewest vertices, then drop
    # the sets that contain another set (decorations, chains of mass insertions)
    best = {}
    for loops, verts, internal in found[lmin]:
        cs = frozenset(c.rstrip("*") for c in verts)
        if cs not in best or len(verts) < len(best[cs][0]):
            best[cs] = (verts, internal)
    minimal = [cs for cs in best if not any(o < cs for o in best)]
    diags = []
    for cs in sorted(minimal, key=lambda c: (len(best[c][0]), sorted(c)))[:max_results]:
        verts, internal = best[cs]
        diags.append({"loops": lmin, "couplings": sorted(cs), "vertices": list(verts),
                      "internal": list(internal)})
    return {"available": True, "lepton_number_conserved": False, "broken_by_vev": broken_by_vev,
            "min_loops": lmin, "diagrams": diags, "complete": complete[0], "max_loops": max_loops}
