"""``hepmate migrate``: bring a work folder up to the layout of this version of HEPmate.

``workspace.yaml`` records the version of the layout (``layout:``; a folder without it has version 1). Each change
of layout is one entry of ``CHANGES``: it finds what is still to do in a folder and does it. A new change of layout is
added here as one more entry and ``workspace.LAYOUT`` is raised; ``hepmate update`` offers to run the pending changes
of every prepared work folder, so nobody needs to know that this command exists.

Changes so far:

1. result folders named before the per-program names (``eft/`` → ``matchete/``, ``dsix/`` → ``dsixtools/``,
   ``spheno_eft/`` → ``spheno_matchete/``), still read by ``Workspace.results`` while they exist;
2. the Spanish folder names of work folders made before 28 Nov 2026 (``modelos/`` → ``models/``,
   ``resultados/`` → ``results/``), still used by ``models_dir``/``results_dir`` while they exist.

Moving a folder is a rename (nothing is copied or deleted). The paths that HEPmate stored inside the results (JSON
files: ``runs.json`` with the commands of the Chain tab, ``scan.json``/``profile.json`` with the configuration that
``--resume`` checks, ``summary.json``, ``figures.json``, ...) and the model selected in each saved conversation of
``hepmate ui`` are rewritten with the new names; the configuration hash of a scan or profile is recomputed so that
``--resume`` still works. Only paths inside the work folder are rewritten (relative ones that start with a moved
folder, and absolute ones under the work folder). The text of conversations and the job logs are left as they were.
"""
import json
import os
import re
from pathlib import Path

import yaml

from .i18n import t
from .workspace import CONFIG, LAYOUT, LEGACY_FOLDERS, MODELS, RESULTS, Workspace

MAX_JSON_BYTES = 50 * 1024 * 1024        # larger JSON files are left alone (none are expected)
HASHED = ("scan.json", "profile.json")   # configuration files of scan/profile with a hash checked by --resume
HASH_EXCLUDED = ("label", "created", "screening_seconds", "hash")


def layout_of(root):
    try:
        d = yaml.safe_load((Path(root) / CONFIG).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    try:
        return int(d.get("layout", 1))
    except (TypeError, ValueError):
        return 1


def _set_layout(root, value):
    f = Path(root) / CONFIG
    d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    if d.get("layout") == value:
        return
    d = {"layout": value, **{k: v for k, v in d.items() if k != "layout"}}
    f.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")


# ------------------------------------------------------------------ the changes
def _results_root(root):
    for name in (RESULTS, LEGACY_FOLDERS[RESULTS]):
        if (root / name).is_dir():
            return root / name
    return None


def _moves_step_folders(root):
    """(old relative path, new relative path) of the result folders with names of before the per-program names."""
    res = _results_root(root)
    out = []
    if res is None:
        return out
    for model in sorted(p for p in res.iterdir() if p.is_dir()):
        for new, old in Workspace.LEGACY_STEPS.items():
            if (model / old).is_dir() and not (model / new).exists():
                out.append(((model / old).relative_to(root).as_posix(), (model / new).relative_to(root).as_posix()))
    return out


def _moves_english(root):
    out, problems = [], []
    for kind in (MODELS, RESULTS):
        old, new = root / LEGACY_FOLDERS[kind], root / kind
        if not old.is_dir():
            continue
        if new.exists() and (not new.is_dir() or any(new.iterdir())):
            problems.append(t("both {0}/ and {1}/ exist: move the files of {0}/ into {1}/ by hand, then delete {0}/",
                              old.name, new.name))
            continue
        out.append((old.name, new.name))
    return out, problems


CHANGES = [
    (1, "result folders with the per-program names (eft/ → matchete/, dsix/ → dsixtools/, spheno_eft/ → "
        "spheno_matchete/)", _moves_step_folders),
    (2, "English names of the work folder (modelos/ → models/, resultados/ → results/)", None),
]


def pending(root):
    """{"layout", "target", "moves": [(old, new)], "problems": [text], "changes": [text]} for a work folder."""
    root = Path(root).resolve()
    moves, changes = [], []
    english, problems = _moves_english(root)
    if english:
        moves += english
        changes.append(CHANGES[1][1])
    if english or _moves_step_folders(root):
        try:
            from .agent.ui import running_instance
            if running_instance(root):
                problems.append(t("hepmate ui is open for this work folder: close it first (Close HEPmate)"))
        except Exception:
            pass
    steps = _moves_step_folders(root)
    if steps:
        moves = steps + moves                     # inside the old results folder first, then the folder itself
        changes.insert(0, CHANGES[0][1])
    return {"root": str(root), "layout": layout_of(root), "target": LAYOUT, "moves": moves, "problems": problems,
            "changes": changes}


def needs_migration(root):
    p = pending(root)
    return bool(p["moves"] or p["problems"]) or (p["layout"] or 1) < LAYOUT


# ------------------------------------------------------------------ rewriting stored paths
def _final_prefixes(moves):
    """Map each old relative prefix to its final new one (a step folder inside resultados/ ends in results/)."""
    folders = dict(m for m in moves if "/" not in m[0])         # modelos -> models, resultados -> results
    out = []
    for old, new in moves:
        head, _, rest = new.partition("/")
        final = folders.get(head, head) + ("/" + rest if rest else "")
        out.append((old, final))
        if "/" in old:                                          # also the path written with the new top folder
            ohead, _, orest = old.partition("/")
            if ohead in folders:
                out.append((folders[ohead] + "/" + orest, final))
    return sorted(set(out), key=lambda x: -len(x[0]))          # longest first


def rewriter(root, moves):
    """A function str -> str that rewrites paths inside the work folder according to the moves."""
    prefixes = _final_prefixes(moves)
    if not prefixes:
        return lambda s: s
    roots = {str(Path(root)), str(Path(root).resolve())}
    alts = "|".join(re.escape(o) for o, _ in prefixes)
    mapping = dict(prefixes)
    absolute = "|".join(re.escape(r.rstrip("/\\")) for r in sorted(roots, key=len, reverse=True))
    end = r"(?=$|[/\\\s\"'),;:])"
    # an absolute path under the work folder, or a relative path at the start of the string or after a separator
    rx_abs = re.compile(r"(?P<pre>(?:" + absolute + r")[/\\])(?P<old>" + alts + r")" + end)
    rx_rel = re.compile(r"(?P<pre>(?:^|(?<=[\s\"'=(,]))(?:\./)?)(?P<old>" + alts + r")" + end)

    def fix(s):
        s = rx_abs.sub(lambda m: m.group("pre") + mapping[m.group("old")], s)
        return rx_rel.sub(lambda m: m.group("pre") + mapping[m.group("old")], s)
    return fix


def _walk(obj, fix):
    if isinstance(obj, str):
        return fix(obj)
    if isinstance(obj, list):
        return [_walk(x, fix) for x in obj]
    if isinstance(obj, dict):
        return {(fix(k) if isinstance(k, str) else k): _walk(v, fix) for k, v in obj.items()}
    return obj


def _rehash(name, old, new):
    """The configuration hash of a scan.json/profile.json after its paths changed, if the stored hash was the hash
    of the stored configuration (else the file is left with its hash; --resume will then refuse it)."""
    from .scan import config_hash
    if name not in HASHED or not isinstance(old, dict) or "hash" not in old:
        return new
    if config_hash({k: v for k, v in old.items() if k not in HASH_EXCLUDED}) != old["hash"]:
        return new
    new = dict(new)
    new["hash"] = config_hash({k: v for k, v in new.items() if k not in HASH_EXCLUDED})
    return new


def rewrite_json_files(folder, fix):
    """Rewrite the paths in every JSON file under ``folder``; the files changed."""
    changed = []
    for f in sorted(Path(folder).rglob("*.json")):
        try:
            if f.stat().st_size > MAX_JSON_BYTES:
                continue
            raw = f.read_text(encoding="utf-8")
            old = json.loads(raw)
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        new = _walk(old, fix)
        new = _rehash(f.name, old, new)
        if new != old:
            tmp = f.with_name(f.name + ".hepmate-tmp")
            tmp.write_text(json.dumps(new, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
            changed.append(f)
    return changed


def _conversations(root, fix):
    """The model file selected in each saved conversation of hepmate ui (the messages are left as they are)."""
    changed = []
    d = Path(root) / ".hepmate-assistant" / "conversations"
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        new = {k: (fix(v) if k in ("model_file",) and isinstance(v, str) else v) for k, v in data.items()}
        if new != data:
            tmp = f.with_name(f.name + ".hepmate-tmp")
            tmp.write_text(json.dumps(new, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
            changed.append(f)
    return changed


# ------------------------------------------------------------------ doing it
def apply(root):
    """Do the pending changes; returns a report. Stops before moving anything if a problem is found."""
    root = Path(root).resolve()
    p = pending(root)
    rep = {**p, "moved": [], "rewritten": [], "done": False}
    if p["problems"]:
        return rep
    cwd = Path.cwd().resolve()
    if any(cwd == root / old or (root / old) in cwd.parents for old, _ in p["moves"]):
        os.chdir(root)                     # Windows cannot rename the folder this process is working in
    for old, new in p["moves"]:
        src, dst = root / old, root / new
        if dst.is_dir() and not any(dst.iterdir()):
            dst.rmdir()                                # an empty models/ made by a newer HEPmate
        os.replace(src, dst)
        rep["moved"].append((old, new))
    fix = rewriter(root, p["moves"])
    res = _results_root(root)
    if res is not None and p["moves"]:
        rep["rewritten"] = [f.relative_to(root).as_posix() for f in rewrite_json_files(res, fix)]
        rep["rewritten"] += [f.relative_to(root).as_posix() for f in _conversations(root, fix)]
    for kind in (MODELS, RESULTS):
        (root / kind).mkdir(exist_ok=True)
    _set_layout(root, LAYOUT)
    rep["layout"], rep["done"] = LAYOUT, True
    return rep


def describe(p):
    lines = []
    if p["changes"]:
        lines.append(t("Work folder {0}: layout {1} → {2}", p["root"], p["layout"] or 1, p["target"]))
        for c in p["changes"]:
            lines.append("  • " + c)
        for old, new in p["moves"]:
            lines.append(f"    {old}/ → {new}/")
    for pr in p["problems"]:
        lines.append("  ✗ " + pr)
    return "\n".join(lines)


def migrate_main(argv):
    import argparse
    import sys
    ap = argparse.ArgumentParser(
        prog="hepmate migrate",
        description=t("Brings a work folder up to the layout of this version of HEPmate (e.g. the folder names "
                      "models/ and results/ instead of modelos/ and resultados/), rewriting the paths stored in "
                      "the results. Without --yes it only lists what would change."))
    ap.add_argument("--yes", action="store_true", help=t("really do it (without it, only a list)"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    ap.add_argument("--workspace", help=t("work folder (def.: searched upwards from the current folder)"))
    a = ap.parse_args(argv)
    from .workspace import find_workspace
    ws = find_workspace(a.workspace)
    if ws is None:
        print(t("✗ No work folder here (no workspace.yaml found upwards)."), file=sys.stderr)
        return 2
    p = pending(ws.root)
    if not (p["moves"] or p["problems"]) and (p["layout"] or 1) >= LAYOUT:
        if a.json:
            print(json.dumps({**p, "done": False, "up_to_date": True}, ensure_ascii=False))
        else:
            print(t("✓ {0} already has the layout of this version ({1}).", ws.root, LAYOUT))
        return 0
    if not a.yes:
        if a.json:
            print(json.dumps({**p, "done": False}, ensure_ascii=False))
        else:
            print(describe(p) or t("Work folder {0}: layout {1} → {2}", p["root"], p["layout"] or 1, p["target"]))
            if not p["problems"]:
                print(t("Nothing has been changed yet. To do it: hepmate migrate --yes"))
        return 1 if p["problems"] else 0
    rep = apply(ws.root)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, default=str))
    elif not rep["done"]:
        print(describe(rep), file=sys.stderr)
        print(t("✗ Nothing was changed."), file=sys.stderr)
    else:
        for old, new in rep["moved"]:
            print(f"  ✓ {old}/ → {new}/")
        if rep["rewritten"]:
            print(t("  ✓ paths updated in {0} files of the results", len(rep["rewritten"])))
        print(t("✓ {0} has the layout of this version ({1}).", ws.root, LAYOUT))
    return 0 if rep["done"] else 1
