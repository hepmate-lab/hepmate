"""Citations for HEPmate, the programs a model analysis used and the model itself (``hepmate cite``).

The references of a model are the INSPIRE texkeys of its ``references:`` block (decisions of the user, 12 Dec
2026): HEPmate writes no citations of its own, and agents fill or change the block only when the user asks explicitly.
``hepmate cite MODEL`` lists them with their INSPIRE links; ``--inspire`` looks them up on INSPIRE (title, authors,
citations, BibTeX, and with ``--reviews`` the most cited reviews that cite each, where earlier independent papers are
usually found); ``--key`` looks up candidates that are not in the YAML."""
import json
import re
from pathlib import Path

from .i18n import t as tr

INSPIRE = "https://inspirehep.net"
TEXKEY = re.compile(r"^[A-Za-z][A-Za-z'.\-]*:(19|20)\d\d[a-z]{2,3}$")

_DATA = Path(__file__).with_name("data") / "references.json"


def load():
    """The references, with HEPmate's version taken from the package (one place for it: ``__version__``)."""
    from . import __version__
    data = json.loads(_DATA.read_text(encoding="utf-8"))
    data["hepmate"]["version"] = __version__
    return data


def used_steps(ws, model_name):
    """Steps whose results folder exists for this model (or every configured one if there is none)."""
    from .steps import STEPS
    out = []
    for st in STEPS:
        for folder in (st.name, st.legacy_results):
            if folder and ws.results(model_name, folder).is_dir():
                out.append(st.name)
                break
    if "flavio" in out and "dsixtools" not in out:      # DsixTools as the runner of flavio (9 Dec 2026)
        f = ws.results(model_name, "flavio") / "summary.json"
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("runner") == "dsixtools":
                out.insert(out.index("flavio"), "dsixtools")
        except (OSError, ValueError):
            pass
    return out


def version_tuple(text):
    """'5.3.41' -> (5, 3, 41); '1.3.0 (HB v1.7, HS v1.1)' -> (1, 3, 0); None when it does not start with a number."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", str(text or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _in_range(v, rng):
    lo, hi = version_tuple(rng.get("from")), version_tuple(rng.get("below"))
    return (lo is None or v >= lo) and (hi is None or v < hi)


def keys_for(step, version, data=None):
    """The references of ``step`` for ``version`` of its program: the keys of the range of ``by_version`` that holds
    it, else (no ranges, a version in none, or no version) the whole list of ``by_step``."""
    data = data or load()
    full = data["by_step"].get(step, [])
    entry = (data.get("by_version") or {}).get(step)
    v = version_tuple(version)
    if not entry or v is None:
        return full
    for rng in entry.get("ranges", []):
        if _in_range(v, rng):
            return rng["keys"]
    return full


def versioned_steps(data=None):
    """{step: program} of the steps whose references depend on the version."""
    data = data or load()
    return {s: e["program"] for s, e in (data.get("by_version") or {}).items()
            if isinstance(e, dict) and e.get("program")}


def versions_used(ws, model_name, steps):
    """{step: {"program", "version", "source"}} for the steps of ``steps`` whose references depend on the version:
    ``source`` "runs" (the latest recorded run of the step for this model with a version of the program), "installed"
    (the one ``doctor`` reads in the work folder) or None (not known: ``version`` None)."""
    from . import runinfo
    data = load()
    led = {}
    if ws is not None and model_name:
        led = runinfo.read_ledger(ws.results_dir / model_name)
    out = {}
    for step, prog in versioned_steps(data).items():
        if step not in steps:
            continue
        best = None
        for key, rec in led.items():
            if runinfo.stage_of(key) != step or not isinstance(rec, dict):
                continue
            ver = (rec.get("versions") or {}).get(prog)
            if ver and (best is None or str(rec.get("finished", "")) > best[0]):
                best = (str(rec.get("finished", "")), ver)
        if best:
            out[step] = {"program": prog, "version": best[1], "source": "runs"}
            continue
        ver = None
        if ws is not None:
            try:
                ver = runinfo.program_versions(ws, step).get(prog)
            except Exception:                    # a probe that fails is a version not known
                ver = None
        out[step] = {"program": prog, "version": ver, "source": "installed" if ver else None}
    return out


def select(steps, versions=None):
    """Reference keys for the given steps, in order, without repeats. ``versions``: those of ``versions_used``
    (a step whose references depend on the version and that has none takes its whole list)."""
    data = load()
    keys = []
    for s in steps:
        ver = ((versions or {}).get(s) or {}).get("version")
        for k in keys_for(s, ver, data):
            if k not in keys:
                keys.append(k)
    return keys


def version_notes(versions):
    """Lines for the output: the version each versioned step was cited for, or that it is not known."""
    lines = []
    for v in (versions or {}).values():
        if v.get("version"):
            where = tr("recorded run of this model") if v["source"] == "runs" else tr("installed in the work folder")
            lines.append(tr("References of {0} for version {1} ({2})", v["program"], v["version"], where))
        else:
            lines.append(tr("The version of {0} is not known (no recorded run with it, and none found in the work "
                            "folder): all its references are listed", v["program"]))
    return lines


def _key(ref, name):
    return name


def bibtex(keys):
    data = load()
    hb = data["hepmate"]
    chunks = [("@misc{hepmate,\n  author = {%s},\n  title = {{%s}},\n  year = {%s},\n  note = {Version %s, %s license},"
               "\n  eprint = {%s},\n  archivePrefix = {arXiv}\n}"
               % (hb["author"], hb["title"], hb["year"], hb["version"], hb["license"], hb["eprint"]))]
    for k in keys:
        r = data["references"][k]
        fields = [("author", r["author"]), ("title", "{" + r["title"] + "}"), ("journal", r.get("journal")),
                  ("volume", r.get("volume")), ("pages", r.get("pages")), ("year", r["year"]),
                  ("note", f"[Erratum: {r['erratum']}]" if r.get("erratum") else None), ("doi", r.get("doi")),
                  ("eprint", r.get("eprint")), ("archivePrefix", "arXiv" if r.get("eprint") else None)]
        body = ",\n".join(f"  {n} = {{{v}}}" for n, v in fields if v)
        chunks.append(f"@{'article' if r['type'] == 'article' else 'misc'}{{{k},\n{body}\n}}")
    return "\n\n".join(chunks) + "\n"


def _plain(s):
    return re.sub(r"\{\\'\\?(\w)\}|\\'\{?\\?(\w)\}?", lambda m: m.group(1) or m.group(2), s).replace("{", "").replace("}", "")


def text(keys):
    data = load()
    hb = data["hepmate"]
    lines = [f"HEPmate {hb['version']}: {_plain(hb['author'])} ({hb['year']}), {hb['title']}, arXiv:{hb['eprint']}."]
    for k in keys:
        r = data["references"][k]
        where = f"{r['journal']} {r['volume']} ({r['year']}) {r['pages']}, " if r.get("journal") else f"({r['year']}) "
        if r.get("erratum"):
            where += f"Erratum: {r['erratum']}, "
        doi = f", doi:{r['doi']}" if r.get("doi") else ""
        lines.append(f"{_plain(r['author'])}: {_plain(r['title'])}. {where}arXiv:{r['eprint']}{doi}")
    return "\n".join(lines)


def as_json(keys):
    data = load()
    return {"hepmate": data["hepmate"], "references": {k: data["references"][k] for k in keys}}


# ---------------------------------------------------------------------- the references of a model
class ReferencesError(ValueError):
    pass


def model_references(spec):
    """The INSPIRE texkeys of the ``references:`` block of a YAML file (a list of strings), in order and without
    repeats; [] when there is none. A malformed block or key raises ``ReferencesError``."""
    import yaml
    try:
        raw = yaml.safe_load(Path(spec).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ReferencesError(str(e))
    refs = raw.get("references") if isinstance(raw, dict) else None
    if refs is None:
        return []
    if not isinstance(refs, list):
        raise ReferencesError(tr("references: must be a list of INSPIRE texkeys (e.g. Name:2006ab)"))
    out, bad = [], []
    for r in refs:
        if isinstance(r, str) and TEXKEY.match(r.strip()):
            if r.strip() not in out:
                out.append(r.strip())
        else:
            bad.append(str(r))
    if bad:
        raise ReferencesError(tr("references: not INSPIRE texkeys: {0}", ", ".join(bad)))
    return out


def inspire_url(texkey):
    from urllib.parse import quote
    return f"{INSPIRE}/literature?q={quote('texkey:' + texkey)}"


def _inspire_get(path, timeout=30):
    """GET from the INSPIRE API (HEPmate's User-Agent and the system's proxy, as ``hepmate get``)."""
    from .programs import _open
    with _open(INSPIRE + path, timeout=timeout) as r:
        return r.read().decode("utf-8")


def inspire_bibtex(texkey):
    """BibTeX of a texkey from INSPIRE ('' when there is no record)."""
    from urllib.parse import quote
    return _inspire_get(f"/api/literature?q={quote('texkey:' + texkey)}&format=bibtex&size=2").strip()


def inspire_lookup(texkeys, reviews=0, bibtex=False):
    """{texkey: None if INSPIRE has no record with it, else its summary (``inspire_record``), with ``reviews`` (the
    most cited reviews citing it) when asked and ``bibtex``}. Network errors propagate as ``OSError``."""
    out = {}
    for k in texkeys:
        rec = inspire_record(k)
        if rec is not None:
            if reviews > 0:
                rec["reviews"] = inspire_reviews_citing(rec["recid"], reviews)
            if bibtex:
                rec["bibtex"] = inspire_bibtex(k)
        out[k] = rec
    return out


def describe(rec, indent=""):
    """A few lines for a record of ``inspire_record`` (and its reviews)."""
    lines = [f"{indent}{rec['title']}", f"{indent}{'; '.join(rec['authors'])} ({rec['date']}; "
             + tr("{0} citations", rec["citations"]) + ")"]
    if rec.get("texkey_inspire") and rec["texkey_inspire"] != rec["texkey"]:
        lines.append(indent + tr("INSPIRE's main texkey for this record: {0}", rec["texkey_inspire"]))
    if "reviews" in rec:
        lines.append(indent + (tr("Most cited reviews that cite it:") if rec["reviews"] else
                               tr("No review on INSPIRE cites it.")))
        for r in rec["reviews"]:
            lines.append(f"{indent}  - {r['texkey']}: {r['title']} ({r['date'][:4]}; "
                         + tr("{0} citations", r["citations"]) + ")")
    return "\n".join(lines)


def inspire_record(texkey):
    """Title, authors, year, citations and record number of a texkey (None when INSPIRE has none)."""
    from urllib.parse import quote
    fields = "titles,authors.full_name,citation_count,texkeys,control_number,earliest_date,document_type"
    d = json.loads(_inspire_get(f"/api/literature?q={quote('texkey:' + texkey)}&fields={fields}&size=2"))
    hits = d.get("hits", {}).get("hits", [])
    if not hits:
        return None
    rec = _summary(hits[0].get("metadata", {}))
    rec["texkey_inspire"], rec["texkey"] = rec["texkey"], texkey
    return rec


def _summary(m):
    authors = [a.get("full_name", "") for a in m.get("authors", [])]
    return {"texkey": (m.get("texkeys") or [""])[0], "recid": m.get("control_number"),
            "title": (m.get("titles") or [{}])[0].get("title", ""),
            "authors": authors[:3] + (["et al."] if len(authors) > 3 else []),
            "date": m.get("earliest_date", ""), "citations": m.get("citation_count", 0),
            "type": ", ".join(m.get("document_type", []))}


def inspire_reviews_citing(recid, size=5):
    """The most cited reviews that cite a record (where the history of an idea and its first papers are usually
    discussed): a list of summaries."""
    from urllib.parse import quote
    fields = "titles,authors.full_name,citation_count,texkeys,control_number,earliest_date,document_type"
    d = json.loads(_inspire_get(f"/api/literature?q={quote(f'refersto:recid:{recid} and tc:r')}"
                                f"&sort=mostcited&size={int(size)}&fields={fields}"))
    return [_summary(h.get("metadata", {})) for h in d.get("hits", {}).get("hits", [])]
