"""A figure exported by HEPmate (hepmate plot --export): this script draws __STEM__.pdf and __STEM__.png from
__STEM__.json (the layers, the axes, the legend and where the numbers come from) and __STEM__.npz (the grids).

    python __STEM__.py              # draws the figure
    python __STEM__.py --layers     # lists the layers that annotations may use, with their levels

HEPmate draws the data the same way every time; this script is where the figure is made to tell them well, by
whoever edits it (the agent, on its own judgment, or you). Change anything about how it LOOKS (colors, line
widths and styles, fonts and sizes, also in hepmate.mplstyle, next to this file, shared by every exported figure
of the folder; the wording of labels and legend, its place; the size of the figure, panels) and add, with any
matplotlib code, what helps a reader see what the data say: names of regions, arrows, callouts, a highlighted
point or line, shading between levels the figure draws, a box with the fixed parameters, an inset. The section
"annotations" below has helpers (text, arrow, box, shade, spot). Do not change WHAT it shows: every line, region,
point and number comes from __STEM__.npz and __STEM__.json or the user (no new levels, lines or regions, no
smoothing or interpolation of your own, no layer left out, no data from anywhere else). The values of the fixed
parameters are those of the point of the run (PARAMS, from __STEM__.json; python __STEM__.py --layers prints
them), not necessarily those of parameters: in the YAML. A limit from a paper is a curve of the user (hepmate plot
--curve, with its source), not an annotation. The provenance is in __STEM__.json ("provenance"). hepmate plot
--export (and --figures with export: true) keeps this script when it exists, so that the edits stay; it then draws
the new data.

Needs numpy and matplotlib only.
"""
import json
import logging
import sys
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                     # noqa: E402
from matplotlib.lines import Line2D                                 # noqa: E402
from matplotlib.patches import Patch                                # noqa: E402
from matplotlib import patheffects                                  # noqa: E402

logging.getLogger("fontTools").setLevel(logging.ERROR)      # TrueType embedding chatters about font timestamps
for _stream in (sys.stdout, sys.stderr):    # the layers have Greek letters and math signs: a console without them
    try:                                    # (Windows' cp1252) shows "?" in their place rather than stopping
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
HERE = Path(__file__).resolve().parent
STEM = "__STEM__"
FORMATS = ("pdf", "png")

spec = json.loads((HERE / f"{STEM}.json").read_text(encoding="utf-8"))
A = np.load(HERE / f"{STEM}.npz")
if (HERE / "hepmate.mplstyle").exists():
    plt.style.use(str(HERE / "hepmate.mplstyle"))


def ls_(v):
    """A line style from JSON: a name, or [offset, [on, off, ...]]."""
    return (v[0], tuple(v[1])) if isinstance(v, list) else v


ax_spec = spec["axes"]
GX, GY = A[spec["grid"]["x"]], A[spec["grid"]["y"]]
FIELDS = spec.get("fields", {})
PARAMS = spec.get("provenance", {}).get("parameters", {})     # point, on_axes, varied, fixed (values), spheno_set
if "--layers" in sys.argv[1:]:
    for name, f in FIELDS.items():
        lv = [10 ** v for v in f["levels"]] if f["log10"] else f["levels"]
        print(f"{name:32s} levels {', '.join(f'{v:.4g}' for v in lv):32s} {f['what']}")
    if PARAMS:
        print(f"\npoint {PARAMS.get('point')}; on the axes: {', '.join(PARAMS.get('on_axes', []))}"
              + (f"; varied: {', '.join(PARAMS['varied'])}" if PARAMS.get("varied") else ""))
        for k, v in PARAMS.get("fixed", {}).items():
            print(f"  {k} = {v}")
        if PARAMS.get("spheno_set"):
            print("  SPheno inputs set by the run: " + ", ".join(PARAMS["spheno_set"]))
    sys.exit(0)
fig, ax = plt.subplots(figsize=ax_spec["figsize"])

# ---------------------------------------------------------------------------------------------------- the layers
pending = []                            # labels of iso-lines, written once the layout is fixed
for it in spec["items"]:
    t = it["type"]
    X, Y = (A[it["gx"]], A[it["gy"]]) if "gx" in it else (GX, GY)
    if t == "zone":                     # where the EFT is not valid, the chain failed, or a search vetoes
        F = A[it["field"]]
        ax.contourf(X, Y, F, levels=[0.5, 2.0], colors=[it["fill"]], zorder=2)
        ax.contour(X, Y, F, levels=[0.5], colors=[it["edge"]], linewidths=0.8, linestyles=[ls_(it["ls"])], zorder=3)
    elif t == "regions":                # filled 1, 2, 3 sigma regions
        F = A[it["field"]]
        ax.contourf(X, Y, F, levels=it["bounds"], colors=it["colors"], zorder=1)
        ax.contour(X, Y, F, levels=it["bounds"][1:], colors=[it["edge"]], linewidths=it["lw"], zorder=2)
    elif t == "tint":                   # the faint 1 sigma region
        ax.contourf(X, Y, A[it["field"]], levels=it["bounds"], colors=[it["color"]], zorder=1)
    elif t == "lines":                  # sigma levels, edges of data, overlays
        ax.contour(X, Y, A[it["field"]], levels=it["levels"], colors=[it["color"]], linestyles=[ls_(it["ls"])],
                   linewidths=it["lw"], zorder=it.get("z", 3))
    elif t == "iso":                    # labeled iso-lines of a column (log10 of it when the levels span decades)
        cs = ax.contour(X, Y, A[it["field"]], levels=it["levels"], colors=[it["color"]], linestyles=[ls_(it["ls"])],
                        linewidths=it["lw"], zorder=3.5)
        if it["spots"]:                 # labels written after the layout (below): their gaps are cut in pixels
            pending.append((cs, dict(zip(it["levels"], it["texts"])), it))
    elif t == "curve":                  # a curve of the user (a limit from a paper)
        x, y = A[it["x"]], A[it["y"]]
        ax.plot(x, y, color=it["color"], ls=ls_(it["ls"]), lw=it["lw"], zorder=4.5, scalex=False, scaley=False)
        if it.get("shade") in ("above", "below"):
            ok = np.isfinite(x) & np.isfinite(y)
            edge = ax_spec["ylim"][1] if it["shade"] == "above" else ax_spec["ylim"][0]
            ax.fill_between(x[ok], y[ok], edge, color=it["color"], alpha=0.15, lw=0, zorder=1.5)   # over the regions
    elif t == "mark":                   # a named point
        ax.plot([it["x"]], [it["y"]], marker="D", ms=4.5, mfc=it["color"], mec="white", mew=0.6, ls="none", zorder=5.5)
        ax.annotate(it["text"], (it["x"], it["y"]), xytext=(4, 3), textcoords="offset points", fontsize=8,
                    color=it["color"], zorder=5.5)
    elif t == "best":                   # the best fit
        ax.plot([it["x"]], [it["y"]], marker="*", ms=10, mfc="white", mec=it["color"], mew=1.0, ls="none", zorder=5,
                clip_on=False)


# ------------------------------------------------------------------------------------------- annotation helpers
extra_handles = []                      # legend entries of the annotations (shade(..., label=...))
HALO = [patheffects.withStroke(linewidth=2.2, foreground="white")]


def layer(name):
    """A layer of the figure by name (python __STEM__.py --layers): its grid X, Y, its values F and its entry
    (levels, in log10 of the quantity when "log10" is true; what it is)."""
    if name not in FIELDS:
        raise KeyError(f"no layer {name!r} in {STEM}.json; the layers are: {', '.join(FIELDS) or 'none'}")
    f = FIELDS[name]
    X, Y = (A[f["gx"]], A[f["gy"]]) if "gx" in f else (GX, GY)
    return X, Y, A[f["field"]], f


def _level(name, f, v):
    """A level given as a value of the quantity (not its log10): it must be one of the levels the figure draws."""
    z = float(np.log10(v)) if f["log10"] else float(v)
    for w in f["levels"]:
        if abs(z - w) <= (0.005 if f["log10"] else 0.01 * max(abs(w), 1e-300)):
            return w
    shown = [10 ** w for w in f["levels"]] if f["log10"] else f["levels"]
    raise ValueError(f"{v:g} is not a level of {name} (its levels: {', '.join(f'{w:.4g}' for w in shown)}): "
                     "an annotation shades or points at what the figure draws, not at a level of its own")


def _inside(name, below, above):
    X, Y, F, f = layer(name)
    if name.startswith("zone:") and below is None and above is None:
        above = 0.5                     # a zone: where it holds
    elif below is None and above is None:
        raise ValueError(f"say below=, above= or both for {name}")
    lo = -np.inf if above is None else (above if name.startswith("zone:") else _level(name, f, above))
    hi = np.inf if below is None else (below if name.startswith("zone:") else _level(name, f, below))
    return X, Y, F, lo, hi


def shade(name, below=None, above=None, color="#9a9890", alpha=0.18, hatch=None, label=None, zorder=1.5):
    """Shade the part of the plane where a layer is below / above one of its levels (both: between two levels; a
    zone: where it holds). A label adds it to the legend."""
    X, Y, F, lo, hi = _inside(name, below, above)
    fin = F[np.isfinite(F)]
    lo, hi = max(lo, float(fin.min()) - 1.0), min(hi, float(fin.max()) + 1.0)
    cs = ax.contourf(X, Y, F, levels=[lo, hi], colors=[color], alpha=alpha, hatches=[hatch],
                     zorder=zorder)
    if hatch and hasattr(cs, "set_hatchcolor"):
        cs.set_hatchcolor(color)
    if label:
        extra_handles.append(Patch(facecolor=color, alpha=alpha, hatch=hatch, edgecolor=color, lw=0, label=label))
    return cs


def _unit(x, y):
    """Data coordinates -> fractions of the axes."""
    (x0, x1), (y0, y1) = ax_spec["xlim"], ax_spec["ylim"]
    lg = np.log10
    u = (lg(x) - lg(x0)) / (lg(x1) - lg(x0)) if ax_spec["logx"] else (np.asarray(x) - x0) / (x1 - x0)
    v = (lg(y) - lg(y0)) / (lg(y1) - lg(y0)) if ax_spec["logy"] else (np.asarray(y) - y0) / (y1 - y0)
    return u, v


_OBST = []


def _obstacles():
    """What a label should keep away from (fractions of the axes): every line the figure draws (each layer at each
    of its levels), the labels of the iso-lines and the marked points."""
    if not _OBST:
        pts = []
        for f in FIELDS.values():
            X, Y = (A[f["gx"]], A[f["gy"]]) if "gx" in f else (GX, GY)
            F = A[f["field"]]
            for w in f["levels"]:
                S = np.where(np.isfinite(F), F - w, np.nan)
                cut = np.zeros(F.shape, bool)
                cut[:, 1:] |= S[:, 1:] * S[:, :-1] < 0
                cut[1:, :] |= S[1:, :] * S[:-1, :] < 0
                pts.append(np.c_[_unit(X[cut], Y[cut])])
        for it in spec["items"]:
            if it["type"] == "iso":
                pts += [np.c_[_unit(*np.array(p, float)[:, None])] for p in it["spots"]]
            elif it["type"] in ("mark", "best"):
                pts.append(np.c_[_unit(np.array([it["x"]]), np.array([it["y"]]))])
        P = np.vstack(pts) if pts else np.zeros((0, 2))
        _OBST.append(P[:: max(1, len(P) // 4000)])
    return _OBST[0]


def spot(name, below=None, above=None):
    """A point well inside the part of the plane where a layer is below / above its levels (a zone: inside it):
    where to write its label. Of the points of the region farthest from its border, the frame, the other lines of
    the figure, the labels of the iso-lines and the marked points, the one nearest their center."""
    X, Y, F, lo, hi = _inside(name, below, above)
    k = max(1, F.shape[0] // 48)
    X, Y, F = X[::k, ::k], Y[::k, ::k], F[::k, ::k]
    u, v = _unit(X, Y)
    inside = np.isfinite(F) & (F > lo) & (F < hi)
    if not inside.any():
        raise ValueError(f"{name}: no part of the plane is in that region")
    pi = np.c_[u[inside], v[inside]]
    po = np.c_[u[~inside], v[~inside]]
    d = np.minimum.reduce([pi[:, 0], 1 - pi[:, 0], pi[:, 1], 1 - pi[:, 1]])
    for P in (po, _obstacles()):
        if len(P):
            d = np.minimum(d, np.sqrt(((pi[:, None, :] - P[None, :, :]) ** 2).sum(-1)).min(axis=1))
    far = d >= 0.9 * d.max()            # the points almost as deep as the deepest: the one nearest their center
    c = pi[far].mean(axis=0)
    i = np.flatnonzero(far)[int(np.argmin(((pi[far] - c) ** 2).sum(-1)))]
    return float(X[inside][i]), float(Y[inside][i])


def text(s, x, y, axes=False, **kw):
    """Text at (x, y): data coordinates, or fractions of the axes with axes=True; with a white halo."""
    kw = {"ha": "center", "va": "center", "fontsize": "small", "color": "#0b0b0b", "zorder": 6,
          "path_effects": HALO, **kw}
    return ax.text(x, y, s, transform=ax.transAxes if axes else ax.transData, **kw)


def arrow(s, to, frm, to_axes=False, frm_axes=False, **kw):
    """An arrow from the text s at frm to the point to (data coordinates, or fractions of the axes)."""
    props = {"arrowstyle": "-|>", "lw": 0.7, "color": kw.pop("color", "#0b0b0b"), "shrinkA": 2, "shrinkB": 2,
             "mutation_scale": 7, **kw.pop("arrowprops", {})}
    kw = {"ha": "center", "va": "center", "fontsize": "small", "color": props["color"], "zorder": 6,
          "path_effects": HALO, **kw}
    return ax.annotate(s, xy=to, xytext=frm, xycoords="axes fraction" if to_axes else "data",
                       textcoords="axes fraction" if frm_axes else "data", arrowprops=props, **kw)


def box(s, loc="upper left", **kw):
    """A text box in a corner of the axes (e.g. the parameters held fixed: PARAMS["fixed"], the values of the point
    of the run; the entries of PARAMS["on_axes"] and PARAMS["varied"] are not fixed)."""
    x = 0.03 if "left" in loc else 0.97
    y = 0.97 if "upper" in loc else 0.03
    kw = {"ha": "left" if "left" in loc else "right", "va": "top" if "upper" in loc else "bottom",
          "fontsize": "small", "zorder": 6,
          "bbox": {"boxstyle": "round,pad=0.3", "fc": "white", "ec": "#bdbcb7", "lw": 0.6, "alpha": 0.9}, **kw}
    return ax.text(x, y, s, transform=ax.transAxes, **kw)


# ------------------------------------------------------------------------------------------------------ the axes
if ax_spec["logx"]:
    ax.set_xscale("log")
if ax_spec["logy"]:
    ax.set_yscale("log")
ax.set_xlim(ax_spec["xlim"])
ax.set_ylim(ax_spec["ylim"])
ax.set_xticks(ax_spec["xticks"], ax_spec["xticklabels"])
ax.set_yticks(ax_spec["yticks"], ax_spec["yticklabels"])
ax.set_xticks(ax_spec.get("xminor", []), minor=True)
ax.set_yticks(ax_spec.get("yminor", []), minor=True)
ax.tick_params(which="minor", labelbottom=False, labelleft=False)
ax.set_xlabel(ax_spec["xlabel"])
ax.set_ylabel(ax_spec["ylabel"])
if ax_spec.get("title"):
    ax.set_title(ax_spec["title"])

# ------------------------------------------------------------------------------------------------- annotations
# Yours. The layers: python __STEM__.py --layers. Levels are values of the quantity (2.30 for 1 sigma, 5000 for an
# iso-line at 5000 GeV, 1e-12 for one at 10^-12), one of those the figure draws. For example:
#   text(r"$1\sigma$", *spot("chi2", below=2.30))
#   arrow("EFT not valid", to=spot("zone:eft"), frm=(0.30, 0.85), frm_axes=True)
#   shade("iso:m(etR)", above=5000, color="#c9a227", alpha=0.12, label=r"$m_{\eta_R} > 5$ TeV")
#   box(r"$\lambda_5 = 10^{-9}$")       # fixed values: PARAMS["fixed"] (the point of the run), not the YAML
# Write < > | _ { } and Greek letters inside $...$: the text font of the paper style prints others in their place.
# (annotations below this line)

# ---------------------------------------------------------------------------------------------------- the legend
handles = []
for h in spec["legend"]:
    if h["kind"] == "patch":
        handles.append(Patch(facecolor=h["facecolor"], edgecolor=h["edgecolor"], lw=h["lw"], ls=ls_(h["ls"]),
                             label=h["label"]))
    else:
        handles.append(Line2D([], [], color=h["color"], ls=ls_(h["ls"]), lw=h["lw"], marker=h["marker"], ms=h["ms"],
                              mfc=h["mfc"], mec=h["mec"], label=h["label"]))
handles += extra_handles
fig.tight_layout()
for cs, texts, it in pending:
    for txt in ax.clabel(cs, fmt=lambda z, t=texts: t.get(z, f"{z:g}"), fontsize=it["fontsize"], inline=True,
                         inline_spacing=2, manual=[tuple(p) for p in it["spots"]]):
        r = (txt.get_rotation() + 180) % 360 - 180          # near-vertical labels read from bottom to top
        txt.set_rotation(r + 180 if r < -80 else r - 180 if r > 100 else r)
        txt.set_zorder(6)                                   # a white halo: a line that crosses it does not cut it
        txt.set_path_effects([patheffects.withStroke(linewidth=2.2, foreground="white")])
extra = []
where = ax_spec.get("legend") or "below"
if handles and where != "none":
    if where == "below":
        bb = ax.get_tightbbox(fig.canvas.get_renderer())
        y0 = ax.transAxes.inverted().transform((0.0, bb.y0))[1]
        leg = ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, y0 - 0.02), borderaxespad=0.0,
                        ncol=2 if len(handles) > 1 else 1, columnspacing=1.2, frameon=False)
        extra.append(leg)
    elif where == "right":
        leg = ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1.0), borderaxespad=0.0,
                        frameon=False)
        extra.append(leg)
    else:
        ax.legend(handles=handles, loc="best", framealpha=0.85)

for fmt in FORMATS:
    fig.savefig(HERE / f"{STEM}.{fmt}", bbox_inches="tight", bbox_extra_artists=extra or None, dpi=300)
print("wrote", ", ".join(f"{STEM}.{fmt}" for fmt in FORMATS))
