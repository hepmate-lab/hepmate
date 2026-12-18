"""The ``plots:`` block of the YAML: the figures of a paper, drawn again from the runs at any time, without
running the chain.

    plots:
      defaults: {style: paper, width: single, formats: [pdf, png]}     # optional; these are the defaults
      plane_p1:                                    # the name of the figure = the name of its files
        from: p1                                   # a profile: its regions (kind: plane)
        iso: ["flavio:BR(mu->egamma)=1e-14,1e-13", "m(etR)"]
        mark: [tev]
      corner_3p:
        from: [s3, f3]                             # several runs: a corner plot (kind: corner)
        params: [mu_eta2, "M_N[1]", lambda5]
      lfv:
        from: s1
        x: m(etR)
        y: BR(mu->egamma)
        color: omega_h2
        logy: true
        curves: [{file: data/meg2.csv, label: MEG II, shade: above}]

Every key is an option of ``hepmate plot`` (``from`` is the label, ``iso``/``mark``/``overlay``/``curves`` are
lists, ``edges: false`` is ``--no-edges``, ``fill`` and ``smooth`` are ``--fill``/``--no-fill`` and
``--smooth``/``--no-smooth``; without them the style decides; ``export: true`` is ``--export exchange/<name>``, a
text ``--export exchange/<text>``: the layers and the script that the agent edits and annotates), so a figure is exactly
``hepmate plot MODEL.yaml LABEL <options>``; ``figures.json`` stores that command for each figure, with the
digest of the tables it read and the versions of HEPmate and matplotlib. The files go to
``results/<Model>/figures/<name>.<format>``.
"""
import json
import shlex
import sys
import time
from pathlib import Path

from .i18n import t as tr

KINDS = ("plane", "scatter", "hist", "corner")
FORMATS = ("pdf", "png", "svg")
# key of a figure -> option of hepmate plot; 'flag' keys are true/false
VALUE_KEYS = {"x": "--x", "y": "--y", "color": "--color", "hist": "--hist", "bins": "--bins", "nsigma": "--nsigma",
              "likelihood": "--likelihood", "style": "--style", "width": "--width", "legend": "--legend",
              "title": "--title", "xlabel": "--xlabel", "ylabel": "--ylabel", "clabel": "--clabel"}
FLAG_KEYS = {"logx": "--logx", "logy": "--logy", "logc": "--logc", "allowed": "--allowed", "limits": "--limits",
             "nodes": "--nodes", "usetex": "--usetex"}
NEGATED_KEYS = {"edges": "--no-edges"}                                     # false -> the option
BOOL_KEYS = {"fill": ("--fill", "--no-fill"), "smooth": ("--smooth", "--no-smooth")}   # true/false; absent: the style
LIST_KEYS = {"where": "--where", "iso": "--iso", "mark": "--mark", "overlay": "--overlay", "curves": "--curve"}
OTHER_KEYS = ("kind", "from", "params", "formats", "export")
DEFAULTS = {"style": "paper", "formats": ["pdf", "png"]}


def all_keys():
    return sorted(set(VALUE_KEYS) | set(FLAG_KEYS) | set(NEGATED_KEYS) | set(BOOL_KEYS) | set(LIST_KEYS) |
                  set(OTHER_KEYS))


def read(spec):
    """{name: figure} from the plots: block, with the defaults applied (empty dict without the block)."""
    import yaml
    with open(spec, encoding="utf-8") as fh:
        block = (yaml.safe_load(fh) or {}).get("plots")
    if block is None:
        return {}
    if not isinstance(block, dict):
        raise ValueError(tr("plots: must be a mapping figure name -> options (and an optional defaults:)"))
    defaults = dict(DEFAULTS)
    d = block.get("defaults") or {}
    if not isinstance(d, dict):
        raise ValueError(tr("plots.defaults must be a mapping of options"))
    _check_keys("defaults", d)
    defaults.update(d)
    out = {}
    for name, fig in block.items():
        if name == "defaults":
            continue
        if not isinstance(fig, dict):
            raise ValueError(tr("plots.{0} must be a mapping of options", name))
        if not str(name).replace("_", "").replace("-", "").replace(".", "").isalnum():
            raise ValueError(tr("plots.{0}: a figure name may have letters, digits, '_', '-' and '.' only", name))
        _check_keys(name, fig)
        out[str(name)] = {**defaults, **fig}
    return out


def _check_keys(name, fig):
    bad = [k for k in fig if k not in all_keys()]
    if bad:
        raise ValueError(tr("plots.{0}: unknown key {1}; the keys are {2}", name, ", ".join(map(str, bad)),
                            ", ".join(all_keys())))


def kind_of(fig):
    k = fig.get("kind")
    if k is None:
        src = fig.get("from")
        if (isinstance(src, (list, tuple)) and len(src) > 1) or fig.get("params"):
            k = "corner"
        elif fig.get("hist"):
            k = "hist"
        elif fig.get("x") and fig.get("y") and not any(fig.get(x) for x in ("iso", "mark", "overlay")) \
                and fig.get("fill", True) is not False:
            k = "scatter"
        else:
            k = "plane"
    if k not in KINDS:
        raise ValueError(tr("Unknown kind '{0}': use plane, scatter, hist or corner", k))
    return k


def _item(key, v):
    """A list item of iso, mark, overlay or curves as the text of its option."""
    if not isinstance(v, dict):
        return str(v)
    first = {"iso": "column", "mark": "name", "overlay": "run", "curves": "file"}[key]
    v = dict(v)
    if first not in v and key == "overlay" and "from" in v:
        v["run"] = v.pop("from")
    if first not in v:
        raise ValueError(tr("An item of {0} needs {1}", key, first))
    head = str(v[first])
    if key == "iso" and v.get("levels") not in (None, "auto"):
        lv = v["levels"] if isinstance(v["levels"], (list, tuple)) else [v["levels"]]
        head += "=" + ",".join(repr(float(x)) for x in lv)
    parts = [head]
    for k, x in v.items():
        if k in (first, "levels"):
            continue
        if ";" in str(x):
            raise ValueError(tr("{0}: the value of {1} cannot contain ';'", key, k))
        parts.append(f"{k}={x}")
    return ";".join(parts)


def argv_of(spec, fig):
    """The arguments of hepmate plot for a figure (without --out)."""
    kind = kind_of(fig)
    src = fig.get("from")
    if not src:
        raise ValueError(tr("A figure needs from: (the label of a scan, a fit or a profile)"))
    labels = [str(s) for s in (src if isinstance(src, (list, tuple)) else [src])]
    if len(labels) > 1 and kind != "corner":
        raise ValueError(tr("Several runs in from: only go with kind: corner"))
    argv = [str(spec), ",".join(labels)]
    if kind == "plane":
        argv.append("--contours")
    elif kind == "corner":
        argv.append("--corner")
        if fig.get("params"):
            ps = fig["params"]
            argv += ["--params", ",".join(map(str, ps)) if isinstance(ps, (list, tuple)) else str(ps)]
    for k, opt in VALUE_KEYS.items():
        if fig.get(k) is not None:
            argv += [opt, str(fig[k])]
    for k, opt in FLAG_KEYS.items():
        if fig.get(k):
            argv.append(opt)
    for k, opt in NEGATED_KEYS.items():
        if fig.get(k) is False:
            argv.append(opt)
    for k, (yes, no) in BOOL_KEYS.items():
        if fig.get(k) is not None:
            argv.append(yes if fig[k] else no)
    for k, opt in LIST_KEYS.items():
        v = fig.get(k)
        if v is None:
            continue
        for item in (v if isinstance(v, (list, tuple)) else [v]):
            argv += [opt, _item(k, item)]
    return argv


def export_of(ws, name, fig):
    """Where a figure is exported (``export: true`` -> exchange/<name>, a text -> exchange/<text>), or None."""
    e = fig.get("export")
    if e in (None, False):
        return None
    if kind_of(fig) != "plane":
        raise ValueError(tr("plots.{0}: export goes with the regions of a plane (kind: plane)", name))
    stem = str(name) if e is True else str(e)
    if not stem.replace("_", "").replace("-", "").replace(".", "").replace("/", "").isalnum():
        raise ValueError(tr("plots.{0}: export is true or a name of letters, digits, '_', '-', '.' and '/'", name))
    return ws.exchange_dir / stem


def formats_of(fig):
    f = fig.get("formats") or DEFAULTS["formats"]
    f = [f] if isinstance(f, str) else list(f)
    bad = [x for x in f if str(x).lower() not in FORMATS]
    if bad:
        raise ValueError(tr("Unknown format {0}: use pdf, png or svg", ", ".join(map(str, bad))))
    return [str(x).lower() for x in f]


def folder(ws, name):
    return ws.results(name, "scan").parent / "figures"


def run(spec, model, name, ws, names=None, out=None):
    """Draw the figures of the plots: block (all, or ``names``); returns {'figures': {...}, 'failed': [...]}.
    A figure that fails (its run does not exist yet, a bad option) is reported and the others are drawn."""
    from . import __version__
    from .__main__ import _plot_parser, plot_run, _rel
    out = out or sys.stdout
    figs = read(spec)
    if not figs:
        raise ValueError(tr("The YAML has no plots: block (see docs/scan-fit-plot.md, 'Figures for a paper')"))
    names = list(names or figs)
    unknown = [n for n in names if n not in figs]
    if unknown:
        raise ValueError(tr("No figure called {0} in plots:; the figures are {1}", ", ".join(unknown), ", ".join(figs)))
    fdir = folder(ws, name)
    ws.require_inside(fdir, "plots:")
    manifest_path = fdir / "figures.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    except ValueError:
        manifest = {}
    manifest.setdefault("figures", {})
    try:
        import matplotlib
        mpl = matplotlib.__version__
    except ImportError:                                   # pragma: no cover - plot_run raises ImportError first
        mpl = None
    print(tr("  Figures of {0}: {1}", name, ", ".join(names)), file=out)
    done, failed = {}, []
    for n in names:
        fig = figs[n]
        try:
            argv = argv_of(spec, fig)
            stem = export_of(ws, n, fig)
            if stem is not None:
                argv += ["--export", str(stem)]
            fmts = formats_of(fig)
            try:
                a = _plot_parser().parse_args(argv)
            except SystemExit:
                raise ValueError(tr("bad options: hepmate plot {0}", shlex.join(argv[1:]))) from None
            outs = [fdir / f"{n}.{f}" for f in fmts]
            notes = _Notes()
            res = plot_run(a, model, name, ws, notes, outs=outs)
        except FileNotFoundError as e:
            failed.append({"figure": n, "error": str(e)})
            print(tr("  ✗ {0}: {1}; make the run first (hepmate scan, fit or profile with that --label)", n, e), file=out)
            continue
        except ValueError as e:
            failed.append({"figure": n, "error": str(e)})
            print(tr("  ✗ {0}: {1}", n, e), file=out)
            continue
        entry = {"files": [str(o) for o in outs], "kind": kind_of(fig), "options": fig,
                 "command": "hepmate plot " + shlex.join(argv[1:]),
                 "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "hepmate": __version__, "matplotlib": mpl,
                 "sources": res.get("sources", [])}
        for k in ("best", "best_chi2", "reference_chi2", "allowed_region_only", "warnings", "iso", "marks",
                  "overlays", "curves", "points", "filled_fraction", "likelihood", "export", "export_kept"):
            if k in res:
                entry[k] = res[k]
        done[n] = entry
        manifest["figures"][n] = entry
        print(tr("  ✓ {0}: {1}", n, ", ".join(_rel(o, ws) for o in outs)), file=out)
        if res.get("export_kept"):
            print(tr("    {0} kept: run it to redraw the edited figure with the new data",
                     ", ".join(_rel(Path(f), ws) for f in res["export_kept"])), file=out)
        elif res.get("export"):
            print(tr("    exported: {0}", ", ".join(_rel(Path(f), ws) for f in res["export"])), file=out)
        for ln in notes.warnings():
            print("  " + ln.strip(), file=out)
        for m in res.get("marks") or []:
            if not m["inside"]:
                print(tr("    the point {0} is outside the plane: not marked", m["name"]), file=out)
        for it in res.get("iso") or []:
            if not it.get("drawn"):
                print(tr("    iso-lines of {0}: no level inside the range of its values", it["column"]), file=out)
    manifest.update({"model": name, "spec": str(spec), "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
    fdir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print(tr("  {0} of {1} figures drawn; their commands and sources are in {2}", len(done), len(names),
             _rel(manifest_path, ws)), file=out)
    return {"figures": done, "failed": failed, "folder": str(fdir), "manifest": str(manifest_path)}


class _Notes:
    """The output of one plot: run() prints a line per figure and repeats only the warnings (⚠)."""
    def __init__(self):
        self.text = []

    def write(self, s):
        self.text.append(s)
        return len(s)

    def flush(self):
        pass

    def warnings(self):
        return [ln for ln in "".join(self.text).splitlines() if "⚠" in ln]
