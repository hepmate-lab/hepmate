"""Tree-level validation of SARAH's model against the YAML, without SPheno.

After ``Start[...]`` SARAH is asked for a few tree-level quantities of the multiplets written
as tensors (d >= 4): mass matrices, gauge vertices and quartic self-couplings, evaluated
numerically in Mathematica. hepmate predicts the same numbers independently:

* masses: from the bilinear terms of the YAML with the Higgs at its VEV;
* gauge vertices: from SU(2) x U(1) alone (photon: eQ; Z: g2 (T3 - Q sW^2)/cW;
  W: g2/sqrt(2) sqrt((j+m)(j-m+1))) -- they test the tensor normalisation and phases and
  the kinetic term (e.g. the factor 1/2 of a real multiplet);
* quartics: from the contractions of the YAML (contractions.py) -- they test how the
  explicit epsTensor/Delta products are read by SARAH.

Only components that are their own mass eigenstates are probed (components that mix with
other fields, like phi1 with H+, are skipped). Magnitudes are compared for the gauge vertices
(SARAH's i and momentum conventions aside); masses and quartics are compared with sign.
"""
import re
from fractions import Fraction

import numpy as np

from . import contractions as ct
from .sarah_gen_util import nplet_info, fname, cname

G1, G2, VEV = 0.36, 0.65, 246.0


def _probe_fields(model):
    """(field, info, [(component, T3, Q, k, block mass name or None)]) of the tensor multiplets.

    Components that are their own mass eigenstate have block None; mixed ones (e.g. phi1 with
    H+, the neutral component with the Higgs) give the name of their mass eigenstate.
    """
    from .ewsb import build_plan
    plan = build_plan(model)
    owner = {}
    for b in plan.scalar_blocks:
        for st in b.states:
            nm = st[5:-1] if st.startswith("conj[") else st
            owner[nm] = None if b.n == 1 else b.mass
    out = []
    for n, f in model.fields.items():
        info = nplet_info(model, f)
        if not info or f.is_fermion:
            continue
        j = Fraction(info["d"] - 1, 2)
        comps = []
        # the neutral component of a real multiplet becomes the real field of its VEV line
        neutral_state = next((re_ for c, _, _, re_ in plan.vevs if c == info["neutral"]), None)
        for k, (e, q) in enumerate(zip(info["entries"], info["charges"])):
            if e.startswith("conj["):
                continue
            key = neutral_state if (q == 0 and neutral_state) else e
            if key not in owner:
                continue
            comps.append((e, j - k, q, k, owner[key]))
        out.append((n, info, comps))
    return out


def _numeric_values(model):
    """Distinct test values for every coupling of the YAML (SARAH symbol -> value)."""
    vals = {}
    for i, t in enumerate(model.declared):
        vals.setdefault(cname(model, t["coupling"]), round(0.11 + 0.07 * i, 4))
    return vals


def probes(model):
    """[(label, Mathematica expression, prediction dict)]."""
    out = []
    vals = _numeric_values(model)
    e = G1 * G2 / np.hypot(G1, G2)
    cw, sw = G2 / np.hypot(G1, G2), G1 / np.hypot(G1, G2)
    for n, info, allc in _probe_fields(model):
        for comp, t3, q, k, blk in allc:
            tot, portal = _mass2(model, n, k, vals)
            expr = f"MassMatrix[{blk}]" if blk else f"TreeMass[{comp}, EWSB]"
            out.append((f"mass {comp}" + (f" (in {blk})" if blk else ""), expr,
                        {"kind": "mass", "value": tot, "alt": tot - 2 * portal}))
        comps = [c[:4] for c in allc if c[4] is None and c[2] != 0]
        for comp, t3, q, k in comps:
            out.append((f"photon {comp}", f"Vertex[{{conj[{comp}], {comp}, VP}}][[2, 1]]",
                        {"kind": "abs", "value": float(e * abs(float(q)))}))
            out.append((f"Z {comp}", f"Vertex[{{conj[{comp}], {comp}, VZ}}][[2, 1]]",
                        {"kind": "abs", "value": float(abs(G2 / cw * (float(t3) - float(q) * sw ** 2)))}))
        names = {k: c for c, _, _, k in comps}
        j = Fraction(info["d"] - 1, 2)
        for c, t3, q, k in comps:
            if k + 1 in names:                    # W+ between T3 = m and m - 1
                m = float(t3)
                w = G2 / np.sqrt(2) * np.sqrt((float(j) + m) * (float(j) - m + 1))
                out.append((f"W {c}-{names[k + 1]}", f"Vertex[{{conj[{c}], {names[k + 1]}, VWp}}][[2, 1]]",
                            {"kind": "abs", "value": float(w)}))
        # quartic self-couplings of the probed components, per coupling of the YAML
        for t in model.declared:
            if not t.get("contraction") and not _all_tensor(model, t):
                continue
            if any(fl != n for fl, _ in t["fields"]) or len(t["fields"]) != 4:
                continue
            sym = cname(model, t["coupling"])
            for a in comps:
                for b in comps:
                    if b[3] < a[3]:
                        continue
                    pred = _quartic(model, t, n, info, a[3], b[3])
                    fields = (f"{{{a[0]}, conj[{a[0]}], {b[0]}, conj[{b[0]}]}}")
                    out.append((f"quartic {a[0]} {b[0]} d/d{plain(sym)}",
                                f"D[Vertex[{fields}][[2, 1]], {sym}]", {"kind": "quartic", "value": complex(pred)}))
    return out


def plain(s):
    return re.sub(r"\\\[([A-Za-z]+)\]", r"\1", s)


def _all_tensor(model, t):
    return all(ct.rank(model, model.fields[n]) is not None for n, _ in t["fields"])


def _term_fields(model, t):
    return [(n, (str(r).strip().endswith(("*", "†")) if model.fields[n].real else cj))
            for (n, cj), r in zip(t["fields"], t["raw"])]


def _config(model, n, info, comps_vals):
    """Field values with only the given components of the multiplet n non-zero (and the
    Higgs at its VEV)."""
    vals = {}
    for m, f in model.fields.items():
        r = ct.rank(model, f)
        if r is None:
            continue
        vals[m] = np.zeros((2,) * r, dtype=complex) if r else np.array(0j)
    for m, f in model.fields.items():
        v = f.sarah.get("vev")
        if v and ct.rank(model, f) == 1:
            from .sarah_gen_util import comp_entries, components
            ent = comp_entries(components(model, f))
            arr = np.zeros(2, dtype=complex)
            arr[ent.index(v["neutral"])] = VEV / np.sqrt(2)
            vals[m] = arr
    comp = np.zeros(info["d"], dtype=complex)
    for k, x in comps_vals.items():
        comp[k] = x
        if info["real"] and info["d"] - 1 - k != k:
            comp[info["d"] - 1 - k] = np.conj(x)
    vals[n] = ct.nplet_tensor(info, comp)
    return vals


def _potential(model, t, vals):
    fields = _term_fields(model, t)
    links = ct.parse(t["contraction"]) if t.get("contraction") else ct.natural_links(model, fields)
    if links is None:
        return 0.0
    ct.validate(model, fields, links)
    fac = float(Fraction(t["factor"]))
    return fac * ct.evaluate(model, fields, links, vals)


def _mass2(model, n, k, cvals):
    """Tree-level mass^2 of the (complex) component k of n (V = M^2 |x|^2), and the part of
    it that comes from terms with other fields (Higgs portal, with the Higgs at its VEV)."""
    info = nplet_info(model, model.fields[n])
    neutral_real = info["real"] and k == (info["d"] - 1) // 2
    x = 0.37 if neutral_real else 0.37 + 0.21j
    vals = _config(model, n, info, {k: x})
    tot = portal = 0.0
    for t in model.declared:
        names = [m for m, _ in t["fields"]]
        if names.count(n) != 2 or any(model.fields[m].is_fermion for m in names):
            continue
        if not _all_tensor(model, t):
            continue
        c = cvals[cname(model, t["coupling"])] * _potential(model, t, vals)
        tot += c
        if len(names) > 2:
            portal += c
    norm = abs(x) ** 2 / (2 if neutral_real else 1)      # real field: V = M^2 x^2 / 2
    return (tot / norm).real, (portal / norm).real


def _quartic(model, t, n, info, ka, kb):
    """d(vertex)/d(coupling) predicted for {a, conj a, b, conj b}: -i x (derivative of V)."""
    x, y = 0.31 + 0.17j, 0.23 - 0.29j
    if ka == kb:
        v = _potential(model, t, _config(model, n, info, {ka: x}))
        c = v / abs(x) ** 4                     # V = c |x|^4 -> d^4 = 4c
        return -1j * 4 * c
    vxy = _potential(model, t, _config(model, n, info, {ka: x, kb: y}))
    vx = _potential(model, t, _config(model, n, info, {ka: x}))
    vy = _potential(model, t, _config(model, n, info, {kb: y}))
    c = (vxy - vx - vy) / (abs(x) ** 2 * abs(y) ** 2)
    return -1j * c


def mathematica_code(model):
    """Code to append after Start[...]: prints 'MCVAL <label> := <InputForm>' lines."""
    vals = _numeric_values(model)
    subs = [f"{s} -> {v}" for s, v in vals.items()]
    subs += [f"g1 -> {G1}", f"g2 -> {G2}", f"v -> {VEV}", f"ThetaW -> ArcTan[{G1}/{G2}]",
             f"e -> {float(G1 * G2 / np.hypot(G1, G2))}",
             "RXi[_] -> 1"]                       # gauge-fixing parameters (Goldstone entries)
    lines = [f"mcSubs = {{{', '.join(subs)}}};"]
    for label, expr, _ in probes(model):
        lines.append(f'Print["MCVAL {label} := ", ToString[InputForm[Quiet[Check[N[({expr}) /. mcSubs], $Failed]]]]];')
    return "\n".join(lines)


def _to_python(s):
    s = s.strip()
    if "$Failed" in s:
        return None
    t = s.replace("{", "[").replace("}", "]").replace("*^", "e")
    t = re.sub(r"\bI\b", "1j", t)
    if re.search(r"[A-Za-z_](?<!e)(?<!j)", re.sub(r"\d+\.?\d*e[-+]?\d+", "", t)):
        return None                              # symbols left: not fully numeric
    try:
        return eval(t, {"__builtins__": {}}, {})
    except Exception:
        return None


def compare(model, stdout, rtol=1e-6):
    """Rows (label, SARAH value, predicted value, status) from the MCVAL lines, and notes.

    status: 'ok'; 'x' (disagrees); '?' (no numeric value from SARAH). Masses also accept the
    Higgs-portal term with the opposite sign ('portal sign': SARAH's automatic contraction of
    that term has the other sign). Quartics are compared up to one common factor for all of
    them (SARAH's convention for the i of a vertex): reported in the notes.
    """
    got = {}
    for m in re.finditer(r"MCVAL (.+?) := (.*)", stdout):
        got[m.group(1).strip()] = m.group(2)
    rows, notes, quart = [], [], []
    for label, _, pred in probes(model):
        raw = got.get(label)
        val = _to_python(raw) if raw is not None else None
        p = pred["value"]
        if val is None:
            rows.append([label, raw, p, "?"])
            continue
        if pred["kind"] == "mass":
            arr = np.array(val, dtype=complex).ravel()
            v = arr[np.argmin(np.minimum(np.abs(arr - p), np.abs(arr - pred["alt"])))].real
            st = ("ok" if abs(v - p) <= rtol * max(1.0, abs(p)) else
                  "portal sign" if abs(v - pred["alt"]) <= rtol * max(1.0, abs(p)) else "x")
            rows.append([label, v, p, st])
        elif pred["kind"] == "abs":
            v = abs(complex(np.array(val, dtype=complex).ravel()[0]))
            rows.append([label, v, p, "ok" if abs(v - p) <= rtol * max(1e-12, p) else "x"])
        else:
            v = complex(np.array(val, dtype=complex).ravel()[0])
            rows.append([label, v, p, None])
            if abs(p) > 1e-12:
                quart.append((len(rows) - 1, v / p))
            else:
                rows[-1][3] = "ok" if abs(v) < 1e-9 else "x"
    if quart:
        ratios = np.array([r for _, r in quart])
        ref = ratios[0]
        same = np.allclose(ratios, ref, rtol=1e-6, atol=1e-9)
        for i, r in quart:
            rows[i][3] = "ok" if (same or abs(r - 1) < 1e-6) else "x"
        if same and abs(ref - 1) > 1e-6:
            notes.append(f"quartic vertices: SARAH = ({ref.real:.6g}{ref.imag:+.6g}i) x prediction for all of them "
                         "(convention for the factor i of a vertex)")
    return rows, notes
