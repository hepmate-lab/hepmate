"""The CKM matrix of an SPheno spectrum whose quarks mix with vector-like quarks (a warning only).

Where the SM quarks mix strongly with vector-like ones, SPheno can reproduce the input quark masses in block MASS
while the mixing matrices give a CKM matrix far from the observed one (DarkBS, 5 Dec 2026: |V_us| = 0.895). Such a
point does not describe the observed quarks. This module computes the matrix of the charged current of the light
quarks from the mixing matrices of the spectrum and compares it with the SM one; HEPmate only warns, it changes
nothing.

* The charged current is summed over the SU(2)_L doublets: V = sum_k Z_UL[:, u_k] Z_DL[:, d_k]^*, where (u_k, d_k)
  are the columns of the up and the down component of the same doublet field and generation (``doublet_pairs``).
  The columns of UULMIX and UDLMIX are SARAH's gauge basis: the left states of the Dirac blocks Fu and Fd in the
  order of ``DEFINITION[EWSB][MatterSector]`` (``ewsb.build_plan``), each with its generations in turn.
* Only the three lightest up and down states enter (rows 1-3; SARAH orders the mass eigenstates by mass).
* The reference is the CKM matrix that SPheno itself uses: block VCKMIN (Wolfenstein parameters) of the input or
  the spectrum, else the defaults of SPheno's ``StandardModel.f90`` (SPheno 4.0.5, unchanged in 4.0.8). SPheno writes no CKM matrix in
  the spectrum of a SARAH model.
* A point is flagged when some |V_ij| differs from the reference by more than 20 % for an element with
  |V_ij(ref)| > 0.01 (V_ub and V_td are left out: too small for one relative tolerance).

Models with only three up and three down quarks are not checked (SPheno builds their CKM matrix from its input).
"""
import cmath
import math

# SPheno 4.0.5, src/StandardModel.f90 (lam_wolf, A_wolf, rho_wolf, eta_wolf), used when VCKMIN is not given
SPHENO_WOLFENSTEIN = (0.22535, 0.811, 0.131, 0.345)
TOLERANCE = 0.20            # relative deviation of |V_ij| that is flagged
MIN_ELEMENT = 0.01          # elements smaller than this in the reference are not compared
UP, DOWN = "uct", "dsb"     # names of the rows and columns


def wolfenstein(lam, A, rho, eta):
    """3x3 CKM matrix (rows u, c, t; columns d, s, b) in the standard parametrization, with s12 = lambda,
    s23 = A lambda^2 and s13 e^{i delta} = A lambda^3 (rho + i eta). Enough for a 20 % tolerance."""
    s12, s23 = lam, A * lam ** 2
    z13 = A * lam ** 3 * complex(rho, eta)
    s13, d = abs(z13), cmath.phase(z13)
    c12, c23, c13 = math.sqrt(1 - s12 ** 2), math.sqrt(1 - s23 ** 2), math.sqrt(1 - s13 ** 2)
    e = cmath.exp(1j * d)
    return [[c12 * c13, s12 * c13, s13 / e],
            [-s12 * c23 - c12 * s23 * s13 * e, c12 * c23 - s12 * s23 * s13 * e, s23 * c13],
            [s12 * s23 - c12 * c23 * s13 * e, -c12 * s23 - s12 * c23 * s13 * e, c23 * c13]]


def reference(*slhas):
    """(CKM matrix, source): VCKMIN of the first SLHA object that has it ('VCKMIN'), else SPheno's defaults."""
    for s in slhas:
        b = (s.blocks if s is not None else {}).get("VCKMIN") or {}
        vals = [b.get((i,)) for i in (1, 2, 3, 4)]
        if all(isinstance(v, (int, float)) for v in vals):
            return wolfenstein(*vals), "VCKMIN"
    return wolfenstein(*SPHENO_WOLFENSTEIN), "spheno_default"


def doublet_pairs(model):
    """{'up': n_up, 'down': n_down, 'pairs': [(column up, column down)]} for the Dirac blocks Fu and Fd of the
    model (columns from 0, SARAH's gauge basis), or None if the model has no such blocks."""
    from .ewsb import _su2_dim, field_comps
    from .sarah_gen import plan
    from .split import for_sarah
    m = for_sarah(model)
    blocks = {b.dirac: b for b in plan(model).fermion_blocks if b.kind == "dirac"}
    if "Fu" not in blocks or "Fd" not in blocks:
        return None
    comps = {}                                    # entry -> (field, position in the multiplet, SU(2)_L dimension, gen)
    for f in m.fields.values():
        if not f.is_fermion:
            continue
        d = _su2_dim(m, f)
        if d == 0:                                # reducible under SU(2)_L (bidoublet): not a doublet
            continue
        for i, c in enumerate(field_comps(m, f)):
            comps[c.entry] = (f.name, i, d, c.gen)

    def columns(block):
        out = []
        for e in block.left:
            fname, i, d, gen = comps.get(e, (None, None, 0, 1))
            out += [(fname, i, d, g) for g in range(gen)]
        return out

    up, down = columns(blocks["Fu"]), columns(blocks["Fd"])
    where = {c: k for k, c in enumerate(down)}
    pairs = []
    for k, (fname, i, d, g) in enumerate(up):
        if fname is None or d != 2:
            continue
        j = next((where[c] for c in where if c[0] == fname and c[2] == 2 and c[3] == g and c[1] != i), None)
        if j is not None:
            pairs.append((k, j))
    return {"up": len(up), "down": len(down), "pairs": pairs}


def _mixing(s, name):
    re = s.matrix(name)
    if not re:
        return None
    im = s.matrix("IM" + name)
    n, m = len(re), len(re[0])
    return [[complex(re[a][b], im[a][b] if im and a < len(im) and b < len(im[a]) else 0.0) for b in range(m)]
            for a in range(n)]


def check(spectrum, pairs, input_slha=None):
    """Compare the CKM matrix of ``spectrum`` (an slha.SLHA) with the reference.

    ``pairs`` is ``doublet_pairs(model)``. Returns None when there is nothing to check (no mixing blocks, or only
    three up and three down quarks); else a dict with ``status`` 'ok', 'off' or 'not_checked' (``reason``), and for
    'ok'/'off' ``V`` (|V_ij|, 3x3), ``reference`` (|V_ij|), ``source``, ``max_deviation`` (relative) and ``worst``
    [(name, |V|, |V ref|)], largest relative deviation first."""
    zu, zd = _mixing(spectrum, "UULMIX"), _mixing(spectrum, "UDLMIX")
    if zu is None or zd is None or (len(zu) <= 3 and len(zd) <= 3):
        return None
    if not pairs or not pairs["pairs"]:
        return {"status": "not_checked", "reason": "no_doublets"}
    if len(zu[0]) != pairs["up"] or len(zd[0]) != pairs["down"]:
        return {"status": "not_checked", "reason": "basis",
                "columns": [pairs["up"], pairs["down"]], "matrices": [len(zu[0]), len(zd[0])]}
    if len(zu) < 3 or len(zd) < 3:
        return {"status": "not_checked", "reason": "fewer_than_three"}
    V = [[abs(sum(zu[a][u] * zd[b][d].conjugate() for u, d in pairs["pairs"])) for b in range(3)] for a in range(3)]
    ref, source = reference(spectrum, input_slha)
    R = [[abs(x) for x in row] for row in ref]
    dev = []
    for a in range(3):
        for b in range(3):
            if R[a][b] > MIN_ELEMENT:
                dev.append((abs(V[a][b] - R[a][b]) / R[a][b], f"V_{UP[a]}{DOWN[b]}", V[a][b], R[a][b]))
    dev.sort(reverse=True)
    worst = max(x[0] for x in dev)
    return {"status": "off" if worst > TOLERANCE else "ok", "V": V, "reference": R, "source": source,
            "max_deviation": worst, "worst": [(n, v, r) for _, n, v, r in dev[:3]]}


def warning(res):
    """The line printed for a point whose CKM matrix is flagged (translated), or None."""
    from .i18n import t
    from .limitations import doc_link as _doc_link
    if not res or res.get("status") != "off":
        return None
    shown = ", ".join(f"|{n}| = {v:.3g} (SM {r:.3g})" for n, v, r in res["worst"][:2]
                      if abs(v - r) > TOLERANCE * r)
    return t("⚠ CKM matrix from UULMIX and UDLMIX far from the SM: {0}. The quarks of this point are not the observed "
             "ones: quark-flavour observables and the production of new states from quarks are not reliable there",
             shown) + " [spheno.ckm_vector_like] (" + _doc_link("spheno.ckm_vector_like") + ")"


class PointCheck:
    """The check at every point of a scan, fit or profile: ``(spectrum path, input path) -> largest relative
    deviation`` for a flagged point, else None. The model's doublet columns are found once; any failure there
    switches the check off (it is only a warning)."""

    def __init__(self, model):
        try:
            self.pairs = doublet_pairs(model)
        except Exception:
            self.pairs = None

    def __call__(self, spc, inp=None):
        if self.pairs is None:
            return None
        from . import slha
        try:
            res = check(slha.read(spc), self.pairs, slha.read(inp) if inp else None)
        except (OSError, ValueError, ZeroDivisionError):
            return None
        if res and res.get("status") == "off":
            return round(res["max_deviation"], 3)
        return None
