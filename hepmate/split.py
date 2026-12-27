"""Generations of SU(2) multiplets with a Majorana mass, written as separate fields for SARAH.

SARAH (tested with 4.15.1) writes the beta function of a Majorana mass ``M Sig.Sig`` of an SU(2)
multiplet of dimension >= 3 with several generations with both generation indices equal
(``MSig[i2,i2]``), and SPheno then stops in the RGE running. With one generation per field the
beta functions are right. So, for SARAH only, a field Sigma with ``gen: n`` (n > 1, SU(2)_L
dimension >= 3, at least one Lagrangian term with Sigma twice) is replaced by n one-generation
fields Sigma1 ... Sigman with the same quantum numbers, and each term with Sigma is rewritten:

* ``M Sigma Sigma`` (factor f)       ->  ``M_k Sigma_k Sigma_k`` (factor f) and
                                         ``M_kl Sigma_k Sigma_l``, k < l (factor 2 f);
* a term with Sigma once (coupling Y) ->  one term per generation with coupling ``Y_k``, whose
                                         index for Sigma is gone (a matrix becomes a vector).

The physics is unchanged (checked against SARAH's code with the one-line fix of the RGE: same
spectrum to every digit). The split fields mix with each other, as the generations did.
Everything else in hepmate (checks, reports, Matchete) keeps the original model. The SPheno
inputs of the original couplings (``MSIN 1 2``, ``YSIN 2 3``, ...) are translated to the new
ones by :func:`translate`.
"""
import copy
import re
from dataclasses import replace
from fractions import Fraction

from .i18n import t as tr

_CACHE_ATTR = "_hepmate_sarah_split"
_DONE_ATTR = "_hepmate_is_split"


def _su2_dim(model, f):
    from .ewsb import _su2_dim as d
    return d(model, f)


def fields_to_split(model):
    """Names of the fermion fields that SARAH needs as separate generations."""
    out = []
    for f in model.fields.values():
        if not f.is_fermion or f.gen < 2 or _su2_dim(model, f) < 3:
            continue
        if any(sum(1 for n, _ in t["fields"] if n == f.name) >= 2 for t in model.declared):
            out.append(f.name)
    return out


def _flavored_order(model, t):
    """Fields of term ``t`` (YAML positions) carrying a generation index, in SARAH's index order:
    the product is written scalars first, then fermions, each group in the YAML order."""
    fl = t["fields"]
    sc = [i for i, (n, _) in enumerate(fl) if not model.fields[n].is_fermion]
    fe = [i for i, (n, _) in enumerate(fl) if model.fields[n].is_fermion]
    return [i for i in sc + fe if model.fields[fl[i][0]].gen > 1]


def _rename_component(text, k):
    """'{Sigp, Sig0, Sigm}' -> '{Sigp1, Sig01, Sigm1}' (also conj[...] and matrices)."""
    return re.sub(r"(?<![A-Za-z0-9_\[])([A-Za-z][A-Za-z0-9]*)(?![A-Za-z0-9\[])",
                  lambda m: m.group(1) if m.group(1) in ("conj", "Sqrt") else m.group(1) + str(k), str(text))


def _latex_index(latex, idx):
    return f"{{{latex}}}_{{{idx}}}" if latex else ""


def for_sarah(model):
    """The model as SARAH should see it (a copy with the split fields), or ``model`` itself."""
    if getattr(model, _DONE_ATTR, False):
        return model
    cached = getattr(model, _CACHE_ATTR, None)
    if cached is not None:
        return cached
    names = fields_to_split(model)
    new = model if not names else _split(model, names)
    new = _lone_majorana_not_conjugated(_sm_vev_named_v(new))
    try:
        setattr(model, _CACHE_ATTR, new)
    except AttributeError:
        pass
    setattr(new, _DONE_ATTR, True)
    return new


def _sm_vev_named_v(model):
    """SARAH's code for the SM (RunSM, the matching) uses the electroweak VEV under the name v (vvSM in SPheno): with
    several doublets the VEV of the SM-like one is called v for SARAH, whatever its name in the YAML (11 Dec 2026: a
    2HDM with VEVs v1 and v2 stopped the build of SPheno at "vvSM=vSM", vvSM undeclared). Its name in the YAML is
    never an input (it is matched to vSM), so nothing else changes."""
    from .ewsb import _sm_higgs
    h = _sm_higgs(model)
    if not h:
        return model
    vev = model.fields[h].sarah.get("vev") or {}
    old = vev.get("name", "v")
    taken = {(f.sarah.get("vev") or {}).get("name") for f in model.fields.values() if f.name != h}
    if old == "v" or "v" in taken:
        return model
    fields = dict(model.fields)
    s = copy.deepcopy(fields[h].sarah)
    s["vev"]["name"] = "v"
    s["_yaml_vev"] = old
    fields[h] = replace(fields[h], sarah=s)
    return replace(model, fields=fields)


def _lone_majorana_not_conjugated(model):
    """A lone Majorana state is its own mass state for SARAH (``ewsb._apply_unmixed``): X -> {nR, conj[nR]}. Written
    in the YAML as conj[nR], as right-handed fields usually are, it would be X -> {conj[nR], conj[conj[nR]]}, so for
    SARAH the component is called nR. The name is a label: the field, its charges and its terms do not change."""
    from .ewsb import build_plan
    probe = replace(model)
    setattr(probe, _DONE_ATTR, True)                    # build_plan must not come back here
    try:
        blocks = build_plan(probe).fermion_blocks
    except Exception:                                   # an incomplete model: whoever needs the plan reports it
        return model
    fields = dict(model.fields)
    for b in blocks:
        name = b.fields[0] if b.fields else ""
        comps = str(fields[name].sarah.get("components", "")) if name else ""
        if b.kind == "majorana" and not b.matrix and b.mass.startswith("conj[") and b.mass in comps:
            fields[name] = replace(fields[name], sarah={**fields[name].sarah,
                                                        "components": comps.replace(b.mass, b.mass[5:-1])})
    return model if fields == model.fields else replace(model, fields=fields)


def _split(model, names):
    from .sarah_gen_util import cname, fname
    fields, declared, tail = {}, [], []
    sarah = copy.deepcopy(model.sarah)
    copts = sarah.setdefault("couplings", {}) or {}
    sarah["couplings"] = copts
    info = {"fields": {}, "couplings": {}}
    for f in model.fields.values():
        if f.name not in names:
            fields[f.name] = f
            continue
        base = fname(f)
        news = []
        for k in range(1, f.gen + 1):
            s = copy.deepcopy(f.sarah)
            s["name"] = f"{base}{k}"
            if "components" in s:
                s["components"] = _rename_component(s["components"], k)
            s["_split_base"] = base                     # block and matrix names as for the original
            s.pop("unmixed", None)
            g = replace(f, name=f"{f.name}{k}", gen=1, sarah=s,
                        latex=_latex_index(f.latex, k), comps=list(f.comps))
            fields[g.name] = g
            news.append(g.name)
        info["fields"][f.name] = news
    for t in model.declared:
        idx = [i for i, (n, _) in enumerate(t["fields"]) if n in names]
        if not idx:
            declared.append(t)
            continue
        split_names = {t["fields"][i][0] for i in idx}
        if len(split_names) > 1 or len(idx) > 2:
            raise NotImplementedError(tr("{0}: terms with more than two fields split into generations are not "
                                         "supported yet (SARAH needs one generation per field for {1})",
                                         t["coupling"], ", ".join(sorted(split_names))))
        fn = t["fields"][idx[0]][0]
        n = model.fields[fn].gen
        sym = cname(model, t["coupling"])
        opt = dict(copts.get(t["coupling"], {}) or {})
        order = _flavored_order(model, t)
        others = [i for i in order if i not in idx]
        if len(idx) == 2 and others:
            raise NotImplementedError(tr("{0}: a term with {1} twice and other fields with generations is not "
                                         "supported yet", t["coupling"], fn))
        if len(idx) == 2:
            from .params import SYM, coupling_symmetry
            if coupling_symmetry(model, t) != SYM:
                # the rewriting below (M_kl Sigma_k Sigma_l with factor 2, the average of [k,l] and [l,k]) is
                # that of a symmetric matrix
                raise NotImplementedError(tr("{0}: a term with {1} twice is split into generations for SARAH only "
                                             "when its coupling is symmetric in flavor", t["coupling"], fn))
        pairs = [((k,), (k,)) for k in range(1, n + 1)] if len(idx) == 1 else \
            [((k, k), (k,)) for k in range(1, n + 1)] + \
            [((k, l), (k, l)) for k in range(1, n + 1) for l in range(k + 1, n + 1)]
        made = []
        for gens, tag in pairs:
            tg = "".join(map(str, tag))
            fl, raw = list(t["fields"]), list(t.get("raw", [None] * len(t["fields"])))
            for pos, k in zip(idx, gens):
                fl[pos] = (f"{fn}{k}", fl[pos][1])
                if raw[pos] is not None:
                    raw[pos] = re.sub(r"^\s*" + re.escape(fn), f"{fn}{k}", str(raw[pos]))
            fac = t["factor"]
            if len(gens) == 2 and gens[0] != gens[1]:
                fac = str(2 * Fraction(str(fac).replace(" ", "")))
            c = f"{t['coupling']}_{tg}"
            o = {key: v for key, v in opt.items() if key not in ("name", "block", "lh_index", "output_name", "latex")}
            o["name"] = f"{sym}{tg}"
            o["_split"] = True                          # MINPAR and output indices after the others
            if "latex" in opt:
                o["latex"] = _latex_index(opt["latex"], tg)
            if "block" in opt and others:
                o["block"] = f"{opt['block']}{tg}"
            copts[c] = o
            tail.append({**t, "coupling": c, "fields": fl, "raw": raw, "factor": fac})
            made.append({"coupling": c, "symbol": o["name"], "gens": gens, "flavored": bool(others)})
        info["couplings"][t["coupling"]] = {"field": fn, "symbol": sym, "position": order.index(idx[0])
                                            if len(idx) == 1 else None, "twice": len(idx) == 2,
                                            "block": opt.get("block", re.sub(r"\\\[([A-Za-z]+)\]", r"\1", sym).upper())
                                            if order else None, "new": made}
    # the new couplings go last, so that the MINPAR and output indices of the others do not move
    declared += tail
    sp = sarah.get("spheno") or {}
    if isinstance(sp.get("minpar"), dict) or isinstance(sp.get("minpar"), list):
        old = set(info["couplings"])
        listed = sp["minpar"].values() if isinstance(sp["minpar"], dict) else sp["minpar"]
        if old & set(map(str, listed)):
            raise ValueError(tr("sarah.spheno.minpar lists {0}, which is split into generations for SARAH: "
                                "remove it (the new couplings get MINPAR entries automatically)",
                                ", ".join(sorted(old & set(map(str, listed))))))
    new = replace(model, fields=fields, declared=declared, sarah=sarah)
    new.split_info = info
    return new


def notes(model):
    """Human-readable lines about the split (empty if nothing is split)."""
    m = for_sarah(model)
    info = getattr(m, "split_info", None)
    if not info:
        return []
    out = []
    for f, news in info["fields"].items():
        cs = [c for c, d in info["couplings"].items() if d["field"] == f]
        out.append(tr("{0}: {1} generations written for SARAH as {2} one-generation fields ({3}); couplings {4} "
                      "split accordingly, SPheno inputs translated (SARAH's RGE of a Majorana mass of an SU(2) "
                      "multiplet with several generations has wrong indices)",
                      f, len(news), len(news), ", ".join(news), ", ".join(cs)))
    return out


def translate(model, assignments):
    """SPheno input assignments for the original couplings -> those of the split model.

    ``assignments``: list of (BLOCK, key tuple, value). Entries of the input blocks of a split
    coupling (``<BLOCK>IN`` and ``IM<BLOCK>IN``) go to MINPAR / IMMINPAR (couplings without other
    generation indices) or to the blocks of the new vector/matrix couplings. Everything else is
    returned unchanged.
    """
    m = for_sarah(model)
    info = getattr(m, "split_info", None)
    if not info or not assignments:
        return list(assignments)
    from .sarah_gen import spheno_info
    try:
        minpar = {sym: i for i, sym in spheno_info(m)["minpar"]}
    except ValueError:
        minpar = {}
    route = {}
    for old, d in info["couplings"].items():
        if not d["block"]:
            continue
        by_gens = {x["gens"]: x for x in d["new"]}
        route[d["block"] + "IN"] = (d, by_gens, False)
        route["IM" + d["block"] + "IN"] = (d, by_gens, True)
    out, sym_vals = [], {}
    for block, key, value in assignments:
        r = route.get(str(block).upper())
        if r is None:
            out.append((block, key, value))
            continue
        d, by_gens, imag = r
        key = tuple(key)
        if d["twice"]:
            a, b = sorted(key[:2])
            x = by_gens.get((a, a) if a == b else (a, b))
            if x is None:
                raise ValueError(tr("{0} {1}: no such entry", block, " ".join(map(str, key))))
            if a != b:
                # SARAH uses (M[k,l] + M[l,k])/2: average the two entries if both are given (after
                # params.mirror_entries both are, with the value of the last one given)
                slot = sym_vals.setdefault((str(block).upper(), a, b), {})
                slot[tuple(key[:2])] = value
                value = sum(slot.values()) / len(slot)
            rest = ()
        else:
            p = d["position"]
            x = by_gens.get((key[p],))
            if x is None:
                raise ValueError(tr("{0} {1}: no such entry", block, " ".join(map(str, key))))
            rest = key[:p] + key[p + 1:]
        if x["flavored"]:
            nb = (m.sarah["couplings"][x["coupling"]].get("block")
                  or re.sub(r"\\\[([A-Za-z]+)\]", r"\1", x["symbol"]).upper())
            out.append((("IM" if imag else "") + nb + "IN", rest, value))
        else:
            i = minpar.get(x["symbol"])
            if i is None:
                raise ValueError(tr("{0}: not in MINPAR of the split model", x["symbol"]))
            out.append(("IMMINPAR" if imag else "MINPAR", (i,), value))
    return out
