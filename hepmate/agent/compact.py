"""Shrink a JSON-like result to a character budget, keeping its structure.

Small local models have small contexts, so a tool result must not flood them: lists are cut to their first items,
long strings to their beginning, deep nesting is summarised, always with a marker that says what was left out. The
full output stays in a file that the model can read with ``read_file`` if it needs more.
"""
import json

# (items per list, characters per string, depth) from mild to harsh
_LEVELS = ((60, 4000, 12), (25, 800, 8), (12, 300, 6), (6, 120, 4), (3, 60, 3), (2, 40, 2))


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, default=str, separators=(",", ":"))


def _shrink(x, items, chars, depth):
    if isinstance(x, str):
        return x if len(x) <= chars else x[:chars] + f"…[+{len(x) - chars} chars]"
    if isinstance(x, (int, float, bool)) or x is None:
        return x
    if depth <= 0:
        if isinstance(x, dict):
            return f"{{…{len(x)} keys: {', '.join(list(map(str, x))[:6])}}}"
        if isinstance(x, (list, tuple)):
            return f"[…{len(x)} items]"
        return str(x)[:chars]
    if isinstance(x, dict):
        keys = list(x)
        out = {k: _shrink(x[k], items, chars, depth - 1) for k in keys[:max(items * 2, 8)]}
        if len(keys) > len(out):
            out["…"] = f"{len(keys) - len(out)} more keys: {', '.join(map(str, keys[len(out):len(out) + 10]))}"
        return out
    if isinstance(x, (list, tuple)):
        out = [_shrink(v, items, chars, depth - 1) for v in list(x)[:items]]
        if len(x) > items:
            out.append(f"…{len(x) - items} more items")
        return out
    return _shrink(str(x), items, chars, depth)


def compact(obj, budget=8000):
    """``obj`` itself if its JSON fits in ``budget`` characters, else a shrunk copy (marked ``"_compacted"``)."""
    if len(dumps(obj)) <= budget:
        return obj
    for items, chars, depth in _LEVELS:
        small = _shrink(obj, items, chars, depth)
        if isinstance(small, dict):
            small = {"_compacted": "shortened to fit; read the full output file for the rest", **small}
        if len(dumps(small)) <= budget:
            return small
    text = dumps(obj)
    return {"_compacted": "shortened to fit; read the full output file for the rest",
            "head": text[:max(budget - 200, 100)]}
