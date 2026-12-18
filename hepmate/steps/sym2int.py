"""The operators allowed by the symmetries of a model, from Sym2Int (with GroupMath), compared with ``check``.

Sym2Int (a Mathematica package that uses GroupMath) lists every gauge- and Lorentz-invariant operator type of a
list of fields up to a mass dimension, with the number of independent operators of each type (flavour included)
and their permutation symmetry. This step translates the YAML into Sym2Int's input, runs
``GenerateListOfCouplings`` with wolframscript on the private copy in ``tools/Sym2Int`` (folders ``Sym2Int/`` and
``GroupMath/``), and compares the result with the operators of ``hepmate check`` (``checks.enumerate_allowed``).

Conventions
-----------
* Every fermion of the YAML is a left-handed Weyl spinor: Lorentz representation ``"L"``; scalars ``"S"``. A
  scalar with ``real: true`` is ``"R"`` (real), everything else ``"C"``. The number of flavours is ``gen``.
* SU(N) representations are given to Sym2Int as Dynkin labels (``{0, 1}`` for the anti-triplet of SU(3)), so the
  sign convention of conjugate representations does not matter; U(1) charges as they are in the YAML (any
  normalisation). The group order is the SU factors of ``gauge:`` and then the U(1) factors, both in YAML order.
* Global symmetries (Z_n and U(1)) are not given to Sym2Int: each operator type has a fixed field content, so it is
  either allowed or forbidden as a whole, and the types that break a global charge are removed here. (Sym2Int 2.3
  still accepts the old ``DiscreteSym`` option but does not use it; checked on 5 Dec 2026 in its source.)
* Sym2Int lists an operator and its hermitian conjugate once. Its count of operators of a type is over the complex
  numbers unless the type is self-conjugate; the real parameters are that count, or twice it. They are counted
  before any field redefinition (rephasings, basis changes) removes some of them.
* Derivatives (``D``) and field strengths (``F(<group>)``, the (1,0) part, so ``F*`` is the (0,1) part) appear from
  dimension 5 on. ``check`` does not list such operators, so they are listed here but left out of the comparison.
* Two uses, in one run up to ``--max-dim``: (i) the check of the implementation, always only up to dimension 4
  (``CHECK_DIM``): the comparison with ``check`` and the allowed types missing from the Lagrangian; (ii) the list of
  the operators above dimension 4 (the effective operators of the model, derivatives and field strengths
  included), a feature of its own, not compared with anything.
* The comparison with ``check``: the same operator types (field content up to an overall conjugation) and, for
  each type, the same number of independent contractions in the convention of ``check``: the gauge singlets of the
  tensor product when a repeated field has at least as many flavours as repetitions, of the symmetric power for a
  single flavour (for 1 < flavours < repetitions ``check`` treats the product as a tensor product and says it is
  approximate; the comparison uses the same convention, and Sym2Int's exact count with flavour is in
  ``n_operators``). Only types with at most two fermions are compared by their count: ``check`` does not count
  Lorentz contractions, which are unique there but not with four fermions (dimension 6 and higher), whose types
  are compared but not their counts (``types_compared_only``).
"""
import json
import re
import shutil
import time
from collections import Counter
from fractions import Fraction
from math import factorial, prod
from pathlib import Path

from ..i18n import t as tr
from ..system import run_text

MARKERS = ("Sym2Int/Sym2Int.m", "GroupMath")
VALIDATED = {"Sym2Int": "2.4", "GroupMath": "1.1.3"}       # tried with these and with 2.3 / 1.1.2 (5 Dec 2026)
MODEL_SYMBOL = "hmModel"
BEGIN, LOADED, FINISHED = "HEPMATE_S2I_BEGIN", "HEPMATE_S2I_LOADED", "HEPMATE_S2I_FINISHED"
RAW = "sym2int_raw.json"
CHECK_DIM = 4            # the comparison with check and the missing terms stop here (decision of 5 Dec 2026)


# ----------------------------------------------------------------------------- the copy in tools/
def find_parts(src):
    """(Sym2Int folder, GroupMath folder) of an installation. ``src`` is the folder that has ``Sym2Int.m`` (as in
    Mathematica's ``Applications/Sym2Int``), or a folder with ``Sym2Int/`` and ``GroupMath/`` inside (such as
    ``Applications`` itself). GroupMath is looked for inside ``src`` and next to it."""
    src = Path(src).expanduser().resolve()
    if not src.is_dir():
        raise FileNotFoundError(tr("Folder {0} does not exist", src))
    s2i = src if (src / "Sym2Int.m").is_file() else src / "Sym2Int"
    if not (s2i / "Sym2Int.m").is_file():
        raise FileNotFoundError(tr("{0} does not look like a Sym2Int installation (Sym2Int.m is missing)", src))
    for gm in (src / "GroupMath", s2i.parent / "GroupMath"):
        if (gm / "GroupMath.m").is_file() or (gm / "Kernel" / "init.m").is_file():
            return s2i, gm
    raise FileNotFoundError(tr("GroupMath is missing: Sym2Int needs it, in a folder GroupMath/ next to the Sym2Int "
                               "folder ({0})", s2i.parent / "GroupMath"))


def install_copy(src, dst, force=False):
    """Copy Sym2Int and GroupMath to ``dst`` (``dst/Sym2Int``, ``dst/GroupMath``; GroupMath's notebooks of
    documentation are left out). Returns {"dir", "renamed", "versions"}."""
    s2i, gm = find_parts(src)
    dst = Path(dst)
    old = None
    if dst.exists():
        if not force:
            raise FileExistsError(tr("{0} already exists. Use --force to redo the copy (the old one is renamed, not "
                                     "deleted).", dst))
        from ..workspace import old_name
        old = old_name(dst)
        dst.rename(old)
    dst.mkdir(parents=True)
    ignore = shutil.ignore_patterns(".git", "__pycache__", "Documentation")
    shutil.copytree(s2i, dst / "Sym2Int", symlinks=True, ignore=ignore)
    shutil.copytree(gm, dst / "GroupMath", symlinks=True, ignore=ignore)
    return {"dir": str(dst), "renamed": str(old) if old else None, "versions": versions(dst)}


def _grep(path, pattern):
    try:
        m = re.search(pattern, Path(path).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    return m.group(1) if m else ""


def versions(folder):
    """{"Sym2Int": ..., "GroupMath": ...} of the copy in ``folder`` ("" when it cannot be read)."""
    folder = Path(folder)
    s2i = folder / "Sym2Int"
    gm = folder / "GroupMath"
    return {"Sym2Int": _grep(s2i / "README", r"Sym2Int\s+v?(\d+(?:\.\d+)+)") or
            _grep(s2i / "Sym2Int.m", r"Version:\s*v?(\d+(?:\.\d+)+)"),
            # README.md first: the PacletInfo.m of GroupMath 1.1.3 still says 1.1.2
            "GroupMath": _grep(gm / "README.md", r"GroupMath\s+v?(\d+(?:\.\d+)+)") or
            _grep(gm / "PacletInfo.m", r'Version\s*->\s*"([^"]+)"')}


def version(folder):
    """One line: ``2.3 (GroupMath 1.1.2)``; "" if Sym2Int's version cannot be read."""
    v = versions(folder)
    if not v["Sym2Int"]:
        return ""
    return v["Sym2Int"] + (f" (GroupMath {v['GroupMath']})" if v["GroupMath"] else "")


# ----------------------------------------------------------------------------- the input
def dynkin(partition):
    """Partition of SU(N) (as in hepmate.groups) -> Dynkin labels."""
    return [partition[i] - partition[i + 1] for i in range(len(partition) - 1)]


def _frac(x):
    x = Fraction(x)
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


def _list(xs):
    return "{" + ", ".join(xs) + "}"


def _wl_string(s):
    """A Wolfram string; a path is written with forward slashes (a backslash starts an escape in Mathematica)."""
    if isinstance(s, Path):
        s = s.as_posix()
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def groups(model):
    """Names of the gauge factors in the order given to Sym2Int: the SU factors, then the U(1) factors."""
    return [n for n, _ in model.su] + list(model.u1)


def model_text(model, symbol=MODEL_SYMBOL):
    """Mathematica lines that define the model for Sym2Int (``gaugeGroup`` and ``fields``)."""
    gg = [f"SU{n}" for _, n in model.su] + ["U1"] * len(model.u1)
    rows = []
    for f in model.fields.values():
        reps = [_list(str(a) for a in dynkin(f.partitions[i])) for i in range(len(model.su))]
        reps += [_frac(f.charges[u]) for u in model.u1]
        lorentz = '"L"' if f.is_fermion else '"S"'
        real = '"R"' if (f.real and not f.is_fermion) else '"C"'
        rows.append(f"{{{_wl_string(f.name)}, {_list(reps)}, {lorentz}, {real}, {int(f.gen)}}}")
    return (f"gaugeGroup[{symbol}] ^= {_list(gg)};\n"
            f"fields[{symbol}] ^= {{\n  " + ",\n  ".join(rows) + "};\n")


def script_text(tool_dir, model, max_dim, out_json):
    """The wolframscript: load the copy of Sym2Int (GroupMath is found through $Path, first in ``tool_dir``), run
    GenerateListOfCouplings and export the result (as Mathematica text) and the timings to ``out_json``."""
    d = Path(tool_dir).resolve()
    return "\n".join([
        "$HistoryLength = 0;",
        f"PrependTo[$Path, {_wl_string(d)}];",
        f'Print["{BEGIN}"];',
        "hmT0 = AbsoluteTime[];",
        f"Block[{{Print}}, Get[{_wl_string(d / 'Sym2Int' / 'Sym2Int.m')}]];   (* its banner is a graphic *)",
        "hmLoad = AbsoluteTime[] - hmT0;",
        f'Print["{LOADED}"];',
        model_text(model),
        f"{{hmT, hmRes}} = AbsoluteTiming[GenerateListOfCouplings[{MODEL_SYMBOL}, MaxOrder -> {int(max_dim)}, "
        "Verbose -> False]];",
        f"Export[{_wl_string(Path(out_json).resolve())}, <|\"ok\" -> ListQ[hmRes], \"seconds_load\" -> hmLoad, "
        "\"seconds\" -> hmT, \"groupmath\" -> ToString[FindFile[\"GroupMath`\"]], "
        "\"result\" -> If[ListQ[hmRes], ToString[hmRes, InputForm], ToString[Head[hmRes]]]|>, \"RawJSON\"];",
        f'Print["{FINISHED}"];',
        ""])


# ----------------------------------------------------------------------------- running it
def run(wolframscript, script, workdir, timeout=300):
    """Run the script with wolframscript in ``workdir``; the log goes to ``sym2int.log``."""
    t0 = time.monotonic()
    log = Path(workdir) / "sym2int.log"
    try:
        # after a timeout the kernel that wolframscript started is stopped too
        text, rc, timed_out = run_text([wolframscript, "-file", str(script)], timeout=timeout, cwd=workdir)
    except FileNotFoundError:
        raise RuntimeError(tr("'{0}' not found", wolframscript))
    Path(log).write_text(text or "", encoding="utf-8")
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return {"returncode": rc, "timed_out": timed_out, "log": str(log), "seconds": round(time.monotonic() - t0, 1),
            "loaded": LOADED in (text or ""), "finished": FINISHED in (text or ""),
            "messages": [ln for ln in lines if "::" in ln][:6], "tail": lines[-8:]}


def parse_result(text):
    """Sym2Int's list (Mathematica InputForm text) -> Python lists. Its entries are integers, lists, True, False
    and Null; anything else raises ValueError."""
    s = text.replace("{", "[").replace("}", "]")
    s = re.sub(r"\bTrue\b", "true", s)
    s = re.sub(r"\bFalse\b", "false", s)
    s = re.sub(r"\bNull\b", "null", s)
    try:
        out = json.loads(s)
    except json.JSONDecodeError as e:
        raise ValueError(tr("Sym2Int's result could not be read ({0}): {1}", e, text[:200]))
    if not isinstance(out, list):
        raise ValueError(tr("Sym2Int's result could not be read ({0}): {1}", "not a list", text[:200]))
    return out


# ----------------------------------------------------------------------------- reading it
def _hooks(lam):
    cols = [sum(1 for r in lam if r > j) for j in range(lam[0])] if lam else []
    return [lam[i] - j - 1 + cols[j] - i for i in range(len(lam)) for j in range(lam[i])]


def dim_sn(lam):
    """Dimension of the irrep of the symmetric group S_k with partition ``lam`` (hook length formula)."""
    return factorial(sum(lam)) // prod(_hooks(lam)) if lam else 1


def operators(model, raw):
    """Sym2Int's entries -> list of operator types:
    {"n", "name", "kind" (plain, derivative, field strength), "content" [(field, conj)] (plain only), "dim",
    "self_conjugate", "n_operators", "n_real", "contractions" (in check's convention, plain only), "repeated",
    "allowed" (by the global symmetries), "broken" (the global symmetries it breaks)}."""
    names = list(model.fields)
    gnames = groups(model)
    out = []
    for entry in raw:
        num, ids, dim, selfc, nops = entry[0], entry[1], entry[2], bool(entry[3]), int(entry[4])
        sym = entry[7] if len(entry) > 7 and isinstance(entry[7], list) else [[], []]
        labels, content, kind = [], [], "plain"
        for i in ids:
            if i == 0:
                labels.append("D")
                kind = "derivative"
            elif abs(i) <= len(names):
                f = names[abs(i) - 1]
                conj = i < 0 and not model.fields[f].real
                labels.append(f + ("*" if conj else ""))
                content.append((f, conj))
            else:
                k = abs(i) - len(names) - 2                       # field strengths are numbered from x + 2
                g = gnames[k] if 0 <= k < len(gnames) else f"#{abs(i)}"
                labels.append(f"F({g})" + ("*" if i < 0 else ""))
                if kind == "plain":
                    kind = "field strength"
        broken = []
        for gname, gkind, n in model.globals:
            q = sum((-1 if c else 1) * model.fields[f].glob[gname] for f, c in content)
            if (gkind == "Z" and q % n) or (gkind != "Z" and q):
                broken.append(gname)
        op = {"n": num, "name": " ".join(labels), "kind": kind, "dim": dim, "self_conjugate": selfc,
              "n_operators": nops, "n_real": nops if selfc else 2 * nops, "allowed": not broken, "broken": broken}
        if kind == "plain":
            from ..checks import canon
            key, _ = canon(model, content)
            op["content"] = [list(x) for x in key]
            op["contractions"] = _contractions(model, ids, names, sym)
            op["repeated"] = sorted({names[abs(ids[g[0] - 1]) - 1] for g in sym[0]}) if sym[0] else []
        out.append(op)
    return out


def _contractions(model, ids, names, sym):
    """Number of independent contractions of a plain operator type in the convention of ``check``."""
    groups_, ylist = (sym + [[], []])[:2]
    total = 0
    for young, count in ylist:
        factor = 1
        for grp, lam in zip(groups_, young):
            f = model.fields[names[abs(ids[grp[0] - 1]) - 1]]
            k = len(grp)
            if f.gen == 1 and k > 1:
                factor *= 1 if len(lam) == 1 else 0     # one flavour: only the fully symmetric combination
            else:
                factor *= dim_sn(lam)                   # distinct flavours (check: tensor product)
        total += count * factor
    return total


def _fmt(content):
    return " ".join(n + ("*" if c else "") for n, c in content)


def compare(model, ops, max_dim):
    """Compare the plain operator types allowed by the global symmetries with ``check``'s (same maximum dimension).
    Returns {"agrees", "n_types", "n_types_check", "only_sym2int", "only_check", "count_differs"}."""
    from ..checks import enumerate_allowed
    mine = {tuple(tuple(x) for x in o["content"]): o for o in ops if o["kind"] == "plain" and o["allowed"]}
    theirs = {tuple(o["content"]): o for o in enumerate_allowed(model, max_dim)}
    only_s = [_fmt(k) for k in mine if k not in theirs]
    only_c = [_fmt(k) for k in theirs if k not in mine]
    differ, lorentz = [], 0
    for k in theirs:
        if k not in mine:
            continue
        if sum(1 for f, _ in k if model.fields[f].is_fermion) > 2:
            lorentz += 1                   # check does not count Lorentz contractions: the type only
            continue
        if theirs[k]["mult"] != mine[k]["contractions"]:
            differ.append({"operator": _fmt(k), "check": theirs[k]["mult"], "sym2int": mine[k]["contractions"],
                           "approximate_in_check": bool(theirs[k]["flags"])})
    return {"agrees": not (only_s or only_c or differ), "n_types": len(mine), "n_types_check": len(theirs),
            "only_sym2int": only_s, "only_check": only_c, "count_differs": differ,
            "types_compared_only": lorentz}


def missing_terms(model, ops):
    """The plain operator types allowed by every symmetry that the Lagrangian of the YAML does not have, and those it
    has fewer times than they have independent contractions: {"missing": [...], "fewer": [...]}."""
    from ..checks import canon
    declared = Counter(canon(model, t["fields"])[0] for t in model.declared)
    missing, fewer = [], []
    for o in ops:
        if o["kind"] != "plain" or not o["allowed"]:
            continue
        key = tuple(tuple(x) for x in o["content"])
        n = declared.get(key, 0)
        if n == 0:
            missing.append({"operator": o["name"], "dim": o["dim"]})
        elif n < o["contractions"]:
            fewer.append({"operator": o["name"], "dim": o["dim"], "declared": n, "contractions": o["contractions"]})
    return {"missing": missing, "fewer": fewer}


def statistics(ops):
    """Per mass dimension: operator types and real parameters (plain and with derivatives or field strengths),
    only the types allowed by the global symmetries."""
    out = {}
    for o in ops:
        if not o["allowed"]:
            continue
        s = out.setdefault(str(o["dim"]), {"types": 0, "real_parameters": 0, "types_D_F": 0,
                                           "real_parameters_D_F": 0})
        if o["kind"] == "plain":
            s["types"] += 1
            s["real_parameters"] += o["n_real"]
        else:
            s["types_D_F"] += 1
            s["real_parameters_D_F"] += o["n_real"]
    return dict(sorted(out.items(), key=lambda kv: int(kv[0])))


def markdown(summary):
    """operators.md: the operator types by dimension, the comparison with check and the missing terms."""
    s = summary
    lines = [f"# Sym2Int: operators of {s['model']} up to dimension {s['max_dim']}", "",
             f"Sym2Int {s['versions'].get('Sym2Int') or '?'}, GroupMath {s['versions'].get('GroupMath') or '?'}. "
             "Fermions are left-handed Weyl spinors; an operator and its hermitian conjugate are listed once. "
             "`#` is Sym2Int's count of independent operators (flavour included; complex unless the type is "
             "self-conjugate) and `real` the real parameters, before field redefinitions.", ""]
    if s.get("globals_filtered"):
        lines += ["Global symmetries applied here (not by Sym2Int): " + ", ".join(s["globals_filtered"]) +
                  f". Removed types: {s['n_removed_by_globals']}.", ""]
    c = s["comparison"]
    lines += [f"## Comparison with `hepmate check` (up to dimension {s.get('check_dim', CHECK_DIM)})", "",
              ("Agrees: " if c["agrees"] else "Differs: ") +
              f"{c['n_types']} operator types (Sym2Int), {c['n_types_check']} (check)." +
              (f" The {c['types_compared_only']} types with four or more fermions are compared as types only "
               "(check does not count their Lorentz contractions)." if c.get("types_compared_only") else "")]
    for k, title in (("only_sym2int", "Only in Sym2Int"), ("only_check", "Only in check")):
        if c[k]:
            lines.append(f"- {title}: " + ", ".join(f"`{x}`" for x in c[k]))
    for d in c["count_differs"]:
        lines.append(f"- `{d['operator']}`: {d['check']} contractions in check, {d['sym2int']} in Sym2Int" +
                     (" (check approximates this case)" if d["approximate_in_check"] else ""))
    m = s["missing"]
    lines += ["", f"## Terms of the Lagrangian (up to dimension {s.get('check_dim', CHECK_DIM)})", ""]
    if not m["missing"] and not m["fewer"]:
        lines.append("Every allowed operator type is in the Lagrangian.")
    for x in m["missing"]:
        lines.append(f"- missing: `{x['operator']}` (dimension {x['dim']})")
    for x in m["fewer"]:
        lines.append(f"- `{x['operator']}`: {x['declared']} terms for {x['contractions']} independent contractions")
    for dim in sorted({o["dim"] for o in s["operators"]}):
        rows = [o for o in s["operators"] if o["dim"] == dim]
        lines += ["", f"## Dimension {dim}", "", "| | operator | # | real | self-conj. | note |", "|---|---|---|---|---|---|"]
        for o in rows:
            note = ("breaks " + ", ".join(o["broken"])) if o["broken"] else ("" if o["kind"] == "plain" else o["kind"])
            lines.append(f"| {o['n']} | `{o['name']}` | {o['n_operators']} | {o['n_real']} | "
                         f"{'yes' if o['self_conjugate'] else ''} | {note} |")
    lines += ["", "## Totals (allowed types)", "", "| dim | types | real parameters | types with D or F | "
              "their real parameters |", "|---|---|---|---|---|"]
    for dim, st in s["statistics"].items():
        lines.append(f"| {dim} | {st['types']} | {st['real_parameters']} | {st['types_D_F']} | "
                     f"{st['real_parameters_D_F']} |")
    return "\n".join(lines) + "\n"


def analyse(model, raw, max_dim):
    """Everything this step says about a model from Sym2Int's entries (run up to ``max_dim``): the comparison with
    check and the missing terms up to dimension ``CHECK_DIM`` only, the statistics and the list of every type."""
    ops = operators(model, raw)
    low = [o for o in ops if o["dim"] <= CHECK_DIM]
    return {"operators": ops, "check_dim": min(max_dim, CHECK_DIM),
            "comparison": compare(model, low, min(max_dim, CHECK_DIM)), "missing": missing_terms(model, low),
            "statistics": statistics(ops), "globals_filtered": [g for g, _, _ in model.globals],
            "n_removed_by_globals": sum(1 for o in ops if not o["allowed"])}
