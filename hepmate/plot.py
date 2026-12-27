"""Plots of a scan, a fit or a profile (matplotlib; PNG, or PDF/SVG by the extension of the file):
x-y scatter colored by a third column, histograms, the regions of a plane (``make_plane_plot``) and the
corner plot of a profile likelihood (``make_corner``).

The table is the ``points.jsonl`` of a scan or a profile or the ``history.jsonl`` of a fit, so the same
command works on all of them. Selections are made on the table (``--where``, ``--allowed``), never by
running the chain again.

Two styles: ``diagnostic`` (the default of ``hepmate plot``: a title with the run, the legend on the right)
and ``paper`` (the default of the ``plots:`` block: the width of one or two columns of a journal, Computer
Modern text through matplotlib's mathtext, no title, TrueType fonts in the PDF, English text whatever the
language of the interface).
"""
import contextlib
import logging
import json
import math
import operator
import re
from pathlib import Path

from . import scan as sc
from . import i18n
from .i18n import t as tr

OPS = {"<=": operator.le, ">=": operator.ge, "==": operator.eq, "!=": operator.ne,
       "<": operator.lt, ">": operator.gt}
# the operator is the last one, followed by a number: a column may have '->' in it (BR(mu->egamma)<1e-13)
_WHERE = re.compile(r"^\s*(.*\S)\s*(<=|>=|==|!=|<|>)\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$")


def find_folder(results_dir, label):
    """results_dir is results/<Model>; the label may belong to a scan, a fit or a profile."""
    for kind, fname in (("scan", "points.jsonl"), ("fit", "history.jsonl"), ("profile", "points.jsonl")):
        d = Path(results_dir) / kind / label
        if (d / fname).is_file():
            return kind, d
    raise FileNotFoundError(tr("No scan, fit or profile called {0}", label))


def load(folder, kind):
    rows = sc.read_rows(Path(folder) / ("history.jsonl" if kind == "fit" else "points.jsonl"))
    flat = []
    for r in rows:
        d = sc.flat(r)
        if "chi2" in r:
            d["chi2"] = r["chi2"]
        flat.append(d)
    return flat


def parse_where(exprs):
    from .decays import canonical
    out = []
    for e in exprs or []:
        m = _WHERE.match(e)
        if not m or re.search(r"[<>=!]$", m.group(1)) or not re.search(r"\w", m.group(1)):
            raise ValueError(tr("Cannot read the condition '{0}': use COLUMN<value (also <=, >, >=, ==, !=)", e))
        out.append((canonical(m.group(1).strip()), OPS[m.group(2)], float(m.group(3))))
    return out


def select(rows, where=(), ok_only=True):
    out = []
    for r in rows:
        if ok_only and r.get("status") != "ok":
            continue
        try:
            if all(op(float(r[c]), v) for c, op, v in where):
                out.append(r)
        except (KeyError, TypeError, ValueError):
            continue                   # the column is missing in this row
    return out


def is_allowed(row, data, nsigma=2.0):
    """All limits satisfied and every Gaussian datum within ``nsigma`` (the user's data only)."""
    from . import likelihood as lk
    try:
        ts = lk.terms(data, row)
    except (KeyError, TypeError):
        return False
    return all((abs(x["pull"]) <= nsigma) if d.kind == "gauss" else x["chi2"] == 0 for d, x in zip(data, ts))


def column(rows, name):
    out = []
    for r in rows:
        try:
            out.append(float(r[name]))
        except (KeyError, TypeError, ValueError):
            out.append(math.nan)
    return out


def check_columns(rows, names):
    from .decays import is_column
    have = {k for r in rows for k in r}
    for n in names:
        if n and n not in have:
            msg = tr("Column {0} not found; available: {1}", n, ", ".join(sorted(have)))
            if is_column(n) and n.startswith("BR("):
                msg += "\n" + tr("A branching ratio is stored only when the run asks for it: --decay '{0}' in scan, fit "
                                 "or profile (or decays: in the YAML block of the command, the likelihood: data or derived:)", n)
            raise ValueError(msg)


DEFAULT_LABELS = {
    "chi2": r"\chi^2", "index": r"\mathrm{evaluation}", "omega_h2": r"\Omega h^2", "xf": r"x_f",
    "dchi2_smelli": r"\Delta\chi^2_{\mathrm{smelli}}", "m_new_min": r"m_{\mathrm{new}}^{\min}\ [\mathrm{GeV}]",
    "matching_scale": r"\mu_{\mathrm{match}}\ [\mathrm{GeV}]",
    "mnu_1": r"m_{\nu_1}\ [\mathrm{eV}]", "mnu_2": r"m_{\nu_2}\ [\mathrm{eV}]", "mnu_3": r"m_{\nu_3}\ [\mathrm{eV}]",
    "dm2_21": r"\Delta m^2_{21}\ [\mathrm{eV}^2]", "dm2_3l": r"\Delta m^2_{3\ell}\ [\mathrm{eV}^2]",
    "s2_12": r"\sin^2\theta_{12}", "s2_13": r"\sin^2\theta_{13}", "s2_23": r"\sin^2\theta_{23}",
    "m_dm": r"m_{\mathrm{DM}}\ [\mathrm{GeV}]",
    "sigma_SI_p": r"\sigma_{\mathrm{SI}}^{p}\ [\mathrm{pb}]", "sigma_SI_n": r"\sigma_{\mathrm{SI}}^{n}\ [\mathrm{pb}]",
    "sigma_SD_p": r"\sigma_{\mathrm{SD}}^{p}\ [\mathrm{pb}]", "sigma_SD_n": r"\sigma_{\mathrm{SD}}^{n}\ [\mathrm{pb}]",
    "BR(mu->egamma)": r"\mathrm{BR}(\mu\to e\gamma)", "BR(tau->egamma)": r"\mathrm{BR}(\tau\to e\gamma)",
    "BR(tau->mugamma)": r"\mathrm{BR}(\tau\to\mu\gamma)",
}
_MASS = re.compile(r"^m\((.+)\)$")


def _math(s):
    return s if "$" in s else f"${s}$"


def _tex_name(name):
    """A SARAH label (etR, Chi_1, hh_1) as text with the subscript after '_' ."""
    base, _, sub = name.partition("_")
    base = base.replace("%", r"\%")
    return rf"\mathrm{{{base}}}" + (rf"_{{{sub}}}" if sub else "")


_GREEK = {"alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "kappa", "lambda", "mu", "nu",
          "xi", "pi", "rho", "sigma", "tau", "phi", "chi", "psi", "omega", "Gamma", "Delta", "Theta", "Lambda",
          "Xi", "Pi", "Sigma", "Phi", "Psi", "Omega"}
_PARAM = re.compile(r"^(Im\()?([A-Za-z]\w*?)(?:\[([\d,\s]+)\])?(\))?$")


def _tex_symbol(name):
    """lambda5 -> \\lambda_5, y_N -> y_N, mu_eta2 -> \\mu_{\\eta 2}: a guess used only when the YAML gives no latex."""
    m = re.match(r"^([A-Za-z]+?)(\d*)$", name)
    if m and m.group(1) in _GREEK:
        return "\\" + m.group(1) + (f"_{{{m.group(2)}}}" if m.group(2) else "")
    base, _, sub = name.partition("_")
    b = ("\\" + base) if base in _GREEK else base
    if not sub:
        return b
    sub = " ".join(("\\" + w) if w in _GREEK else w for w in re.findall(r"[A-Za-z]+|\d+", sub))
    return f"{b}_{{{sub}}}"


def param_label(model, col):
    """LaTeX label of a parameter of the Lagrangian from the model: the ``latex`` of sarah.couplings (or a guess
    from the name), the indices of a matrix element, Im(...), and the units from the term (a scalar bilinear is a
    mass squared, a fermion bilinear or a cubic scalar coupling a mass). None if ``col`` is not such a name."""
    m = _PARAM.match(str(col).strip())
    if not m or bool(m.group(1)) != bool(m.group(4)):
        return None
    name, idx = m.group(2), m.group(3)
    terms = [t for t in getattr(model, "declared", []) if t.get("coupling") == name]
    if not terms:
        return None
    meta = ((getattr(model, "sarah", None) or {}).get("couplings") or {}).get(name) or {}
    tex = meta.get("latex") or _tex_symbol(name)
    fields = terms[0]["fields"]
    if idx:
        ii = [x.strip() for x in idx.split(",")]
        if len(ii) == 1 and len(fields) == 2 and fields[0][0] == fields[1][0]:
            ii = ii * 2                                       # M_N[1]: the diagonal element of a symmetric matrix
        tex = f"({tex})_{{{''.join(ii)}}}"
    if m.group(1):
        tex = rf"\mathrm{{Im}}\,{tex}"
    spins = [getattr(model.fields.get(f), "is_fermion", False) for f, _ in fields]
    unit = ""
    if len(fields) == 2 and not any(spins):
        unit = r"\ [\mathrm{GeV}^2]"
    elif (len(fields) == 2 and all(spins)) or (len(fields) == 3 and not any(spins)):
        unit = r"\ [\mathrm{GeV}]"
    return _math(tex + unit)


def _particle_tex(tok):
    if re.fullmatch(r"[+-]?\d+", tok):
        return tok
    anti = tok.endswith("^*")
    return _tex_name(tok[:-2] if anti else tok) + ("^{*}" if anti else "")


def _decay_label(col):
    """width(hh) -> Γ_hh [GeV]; BR(hh->VWp,VWp^*) -> BR(hh → VWp VWp*) (hepmate.decays); None for another column."""
    from . import decays as dc
    try:
        p = dc.parse(col)
    except ValueError:
        return None
    if p is None:
        return None
    kind, parent, products = p
    if kind == "width":
        return rf"\Gamma_{{{_particle_tex(parent)}}}\ [\mathrm{{GeV}}]"
    return rf"\mathrm{{BR}}({_particle_tex(parent)}\to " + r"\,".join(_particle_tex(x) for x in products) + ")"


_FLAVIO = re.compile(r"^flavio:(.+)$")
_DLOGL = re.compile(r"^dlogL:(.+)$")


def label_for(col, custom=None):
    """Axis label of a column: the user's (``labels:`` of the YAML), a built-in one, or a derived one.

    Masses ``m(<label>)`` become ``m_{label}`` [GeV]; unknown columns keep their name. The text is
    mathtext (works without LaTeX); ``$...$`` in a custom label is accepted too.
    """
    if custom and col in custom:
        return _math(str(custom[col]))
    if col in DEFAULT_LABELS:
        return _math(DEFAULT_LABELS[col])
    m = _MASS.match(col)
    if m:
        return _math(rf"m_{{{_tex_name(m.group(1))}}}\ [\mathrm{{GeV}}]")
    dec = _decay_label(col)
    if dec:
        return _math(dec)
    m = _FLAVIO.match(col)
    if m and m.group(1) in DEFAULT_LABELS:
        return _math(DEFAULT_LABELS[m.group(1)] + r"\ (\mathrm{flavio})")
    m = _DLOGL.match(col)
    if m:
        return _math(rf"\Delta\log L_{{\mathrm{{{m.group(1).replace(':', '{:}')}}}}}")
    return col


def default_name(x, y, hist):
    safe = lambda s: re.sub(r"[^A-Za-z0-9_.-]+", "_", s).strip("_")
    return f"hist_{safe(hist)}.png" if hist else f"{safe(y)}_vs_{safe(x)}.png"


# --------------------------------------------------------------------------- styles
STYLES = ("diagnostic", "paper")
WIDTHS = {"single": 3.4, "double": 7.0}                 # inches: one and two columns of a journal page
LEGENDS = ("right", "below", "inside", "none")
_state = {"style": "diagnostic"}


def width_inches(width, default="single"):
    """'single' (3.4 in), 'double' (7.0 in) or a number of inches."""
    w = default if width in (None, "") else width
    if isinstance(w, str) and w.strip().lower() in WIDTHS:
        return WIDTHS[w.strip().lower()]
    try:
        x = float(w)
    except (TypeError, ValueError):
        raise ValueError(tr("Bad width '{0}': use single, double or a number of inches", width)) from None
    if not 1.0 <= x <= 20.0:
        raise ValueError(tr("Bad width '{0}': use single, double or a number of inches", width))
    return x


def check_style(style):
    if style not in STYLES:
        raise ValueError(tr("Unknown style '{0}': use diagnostic or paper", style))
    return style


def _rc(style, usetex, size):
    rc = {"text.usetex": bool(usetex)}
    if style == "paper":
        rc.update({"font.family": "serif", "font.serif": ["cmr10", "Computer Modern Roman", "DejaVu Serif"],
                   "mathtext.fontset": "cm", "axes.formatter.use_mathtext": True, "axes.unicode_minus": False,
                   "font.size": size, "axes.labelsize": size, "axes.titlesize": size, "legend.fontsize": size - 2,
                   "xtick.labelsize": size - 1, "ytick.labelsize": size - 1, "axes.linewidth": 0.6,
                   "xtick.direction": "in", "ytick.direction": "in", "xtick.top": True, "ytick.right": True,
                   "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.minor.width": 0.4,
                   "ytick.minor.width": 0.4, "lines.linewidth": 1.0, "pdf.fonttype": 42, "ps.fonttype": 42,
                   "savefig.dpi": 300, "legend.handlelength": 1.6, "hatch.linewidth": 0.5})
    return rc


@contextlib.contextmanager
def drawing(style="diagnostic", usetex=False, size=8):
    """matplotlib (Agg) with the rc settings of a style, restored afterwards. In the paper style the texts of
    HEPmate are written in English, whatever the language of the interface (a figure goes into a paper)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    check_style(style)
    lang, old = i18n.get_language(), _state["style"]
    quiet = logging.getLogger("fontTools")                # TrueType embedding chatters about font timestamps
    level = quiet.level
    quiet.setLevel(logging.ERROR)
    if style == "paper":
        i18n.set_language("en")
    _state["style"] = style
    try:
        with plt.rc_context(_rc(style, usetex, size)):
            yield plt
    finally:
        _state["style"] = old
        quiet.setLevel(level)
        if i18n.get_language() != lang:
            i18n.set_language(lang)


_UNICODE_MATH = {"σ": r"\sigma", "Δ": r"\Delta", "χ": r"\chi", "²": r"^2", "·": r"\cdot", "≤": r"\leq",
                 "≥": r"\geq", "×": r"\times", "μ": r"\mu", "η": r"\eta", "τ": r"\tau", "γ": r"\gamma"}


# ASCII characters that cmr10 (and LaTeX's own text font) has at other places: outside $...$ "<" is printed as an
# inverted exclamation mark, ">" as an inverted question mark, "_" as a dot, "{", "|" as dashes, "}" as an accent, "\\" as
# a quote
_ASCII_MATH = {"->": r"\to", "<=": r"\leq", ">=": r"\geq", "<": "<", ">": ">", "|": "|", "_": r"\_", "{": r"\{", "}": r"\}",
               "\\": r"\backslash", "~": r"\sim"}
_MATH_PART = re.compile(r"((?<!\\)\$(?:\\.|[^$\\])+\$)")
_PLAIN_TOKEN = re.compile("[" + "".join(_UNICODE_MATH) + r"]+|\\\$|\$|->|<=|>=|[<>|_{}\\~]")
_TEX_TOKEN = re.compile("[" + "".join(_UNICODE_MATH) + r"]+|\\[A-Za-z]+|\\.|\$|->|<=|>=|[<>|_{}\\~%#&^]")


def _txt(s):
    """Text for the current style. The Computer Modern font of the paper style and LaTeX (``usetex``) print some
    characters outside math as others (< > | _ { } \\) or not at all (σ, Δ, χ², · ...): outside $...$ they become
    mathtext; a pair of straight double quotes becomes curly. With ``usetex`` the characters that LaTeX reads as
    commands (% # & ^) are escaped too; a text with a backslash is taken as LaTeX of the user, so its { } ~ stay."""
    tex = bool(_state.get("usetex"))
    if s is None or (_state["style"] != "paper" and not tex):
        return s
    parts = _MATH_PART.split(str(s))                     # text, math, text, ...
    latex = tex and any("\\" in p for p in parts[::2])
    quotes = sum(p.count('"') for p in parts[::2])
    seen = 0

    def token(m):
        c = m.group(0)
        if c[0] in _UNICODE_MATH:
            return "$" + "".join(_UNICODE_MATH[x] + " " for x in c).strip() + "$"
        if c == "$":                                      # without its pair: a dollar sign
            return r"\$"
        if len(c) > 1 and c[0] == "\\":                    # an escaped character or a command
            return c
        if latex and c in "{}~":
            return c
        if c == "^":
            return r"\^{}"
        if c in "%#&":
            return "\\" + c
        return "$" + _ASCII_MATH[c] + "$"

    out = []
    for k, part in enumerate(parts):
        if k % 2:
            out.append(part)
            continue
        part = (_TEX_TOKEN if tex else _PLAIN_TOKEN).sub(token, part)
        if quotes and quotes % 2 == 0:
            for _ in range(part.count('"')):
                part = part.replace('"', "''" if seen % 2 else "``", 1)
                seen += 1
        out.append(part)
    return "".join(out)


def _sigma(name):
    """'2σ' -> '$2\\sigma$' (mathtext in every style)."""
    return re.sub(r"(\d+(?:\.\d+)?)σ", r"$\1\\sigma$", str(name))


def _figsize(style, width, kind):
    """Size of a figure (inches) for the style; ``kind`` is plane, scatter, hist or corner."""
    if style != "paper":
        if kind == "corner":
            return (width_inches(width, 9.0),) * 2
        return {"plane": (6.6, 4.9), "scatter": (6.4, 4.6), "hist": (6.4, 4.6)}[kind]
    w = width_inches(width, "double" if kind == "corner" else "single")
    if kind == "corner":
        return w, w
    return w, w * (0.80 if kind == "plane" else 0.75)


def _font_size(style, width, kind):
    if style != "paper":
        return 10
    return 11 if width_inches(width, "double" if kind == "corner" else "single") >= 5 else 10   # 9, 8 until 12 Dec 2026


def _legend(fig, ax, handles, where, style, ncol=None):
    """Place the legend: right of the axes, below them (under the axis label), inside (best place) or nowhere.
    Call it after the layout (``fig.tight_layout``): a legend below or on the right is kept out of the layout, so
    it never shrinks the axes, and ``bbox_inches='tight'`` adds it to the saved figure."""
    if not handles or where == "none":
        return None
    fs = 7.5 if style != "paper" else None
    kw = {"handles": handles, "frameon": False}
    if fs:
        kw["fontsize"] = fs
    if where == "right":
        leg = ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), borderaxespad=0.0, **kw)
        leg.set_in_layout(False)
        fig._hepmate_extra = [leg]                         # added to the saved figure by _save
        return leg
    if where == "below":
        bb = ax.get_tightbbox(fig.canvas.get_renderer())
        y = ax.transAxes.inverted().transform((0.0, bb.y0))[1]
        leg = ax.legend(loc="upper center", bbox_to_anchor=(0.5, y - 0.02), borderaxespad=0.0,
                        ncol=ncol or (2 if len(handles) > 1 else 1), columnspacing=1.2, **kw)
        leg.set_in_layout(False)
        fig._hepmate_extra = [leg]
        return leg
    kw["frameon"] = True
    leg = ax.legend(loc="best", framealpha=0.85, **kw)
    leg.get_frame().set_linewidth(0.4)
    return leg


def _save(fig, out):
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, bbox_inches="tight", bbox_extra_artists=getattr(fig, "_hepmate_extra", None),
                dpi=300 if _state["style"] == "paper" else None)


# --------------------------------------------------------------------------- options written as text
def parse_spec(text, first):
    """'FILE;label=LZ 2024;shade=above' -> {first: 'FILE', 'label': 'LZ 2024', 'shade': 'above'}."""
    out = {}
    for k, part in enumerate(str(text).split(";")):
        part = part.strip()
        if not part:
            continue
        if k == 0 and ("=" not in part or first == "column"):
            out[first] = part
            continue
        key, sep, val = part.partition("=")
        if not sep:
            raise ValueError(tr("Cannot read '{0}': write {1};key=value;...", text, first.upper()))
        out[key.strip()] = val.strip()
    if first not in out:
        raise ValueError(tr("Cannot read '{0}': write {1};key=value;...", text, first.upper()))
    return out


_NUMS = re.compile(r"^\s*[-+0-9.eE]+(\s*,\s*[-+0-9.eE]+)*\s*$")


def parse_iso(text):
    """'flavio:BR(mu->egamma)=1e-13,1e-14' -> {'column': ..., 'levels': [1e-13, 1e-14]}; without '=' the
    levels are chosen automatically; ';label=TEXT' names the lines in the legend."""
    if isinstance(text, dict):
        lv = text.get("levels")
        if lv in (None, "auto"):
            lv = None
        elif not isinstance(lv, (list, tuple)):
            lv = [lv]
        return {"column": _canonical(str(text["column"])), "levels": None if lv is None else [float(v) for v in lv],
                "label": text.get("label")}
    s, label = str(text), None
    if ";" in s:
        s, extra = s.split(";", 1)
        d = parse_spec("x;" + extra, "x")
        bad = [k for k in d if k not in ("x", "label")]
        if bad:
            raise ValueError(tr("Unknown key {0} of an iso-line; use COLUMN[=v1,v2][;label=...]", ", ".join(bad)))
        label = d.get("label")
    col, sep, rest = s.rpartition("=")
    if sep and _NUMS.match(rest):
        return {"column": _canonical(col.strip()), "levels": [float(v) for v in rest.split(",")], "label": label}
    return {"column": _canonical(s.strip()), "levels": None, "label": label}


def _canonical(col):
    from .decays import canonical
    return canonical(col)


CURVE_KEYS = ("file", "label", "shade", "x_factor", "y_factor")


def parse_curve(spec):
    """A curve of the user: 'FILE;label=...;shade=above|below;x_factor=..;y_factor=..' or the same as a dict."""
    d = dict(spec) if isinstance(spec, dict) else parse_spec(spec, "file")
    bad = [k for k in d if k not in CURVE_KEYS]
    if bad:
        raise ValueError(tr("Unknown key {0} of a curve; use {1}", ", ".join(bad), ", ".join(CURVE_KEYS)))
    shade = str(d.get("shade") or "none").lower()
    if shade not in ("none", "above", "below"):
        raise ValueError(tr("Curve {0}: shade must be above, below or none", d.get("file")))
    try:
        xf, yf = float(d.get("x_factor", 1.0)), float(d.get("y_factor", 1.0))
    except (TypeError, ValueError):
        raise ValueError(tr("Curve {0}: x_factor and y_factor must be numbers", d.get("file"))) from None
    return {"file": str(d["file"]), "label": d.get("label"), "shade": shade, "x_factor": xf, "y_factor": yf}


def read_curve(spec, base_dir=None):
    """The points of a curve file, in the order of the file (an exclusion contour may turn back); a blank line
    or a line 'nan nan' starts a new piece. Columns separated by commas, semicolons or spaces; '#' comments; a
    header line before the numbers is skipped."""
    c = parse_curve(spec)
    p = Path(c["file"]).expanduser()
    if not p.is_absolute() and base_dir is not None:
        p = Path(base_dir) / p
    if not p.is_file():
        raise ValueError(tr("Curve not found: {0}", p))
    xs, ys, seen = [], [], False
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            if seen:
                xs.append(math.nan)
                ys.append(math.nan)
            continue
        f = [x for x in re.split(r"[,;\s]+", ln) if x]
        try:
            x, y = float(f[0]), float(f[1])
        except (ValueError, IndexError):
            if seen:
                raise ValueError(tr("Curve {0}: cannot read the line '{1}'", p, ln)) from None
            continue
        seen = True
        xs.append(x * c["x_factor"])
        ys.append(y * c["y_factor"])
    if sum(1 for x in xs if x == x) < 2:
        raise ValueError(tr("Curve {0}: needs at least two points", p))
    return dict(c, path=str(p), x=xs, y=ys)


CURVE_COLORS = ["#111111", "#6c3fa0", "#b8860b", "#2c3e50"]
CURVE_STYLES = ["-", "--", "-.", ":"]


SHADE_ALPHA = 0.15                                         # the side that a curve excludes (also in data/figure_script.py)
SHADE_Z = 1.5                                              # on a plane: over the regions (1), under contours and zones (2)
SHADE_Z_POINTS = 0.5                                       # scatter plot: under the points (1), whose color is a value


def _draw_curves(ax, curves, shade_z=SHADE_Z):
    """Curves of the user (limits from papers, for instance) on the axes as they are; they never move the frame
    set by the points. ``shade_z`` is the zorder of the shading of the excluded side. Returns legend handles."""
    import numpy as np
    from matplotlib.lines import Line2D
    handles = []
    xl, yl = ax.get_xlim(), ax.get_ylim()
    for k, c in enumerate(curves):
        col, ls = CURVE_COLORS[k % len(CURVE_COLORS)], CURVE_STYLES[k % len(CURVE_STYLES)]
        x, y = np.array(c["x"], float), np.array(c["y"], float)
        ax.plot(x, y, color=col, ls=ls, lw=1.3, zorder=4.5, scalex=False, scaley=False)
        _rec("curve", x=x, y=y, color=col, ls=ls, lw=1.3, shade=c.get("shade"), what=str(c.get("file")))
        if c.get("shade") in ("above", "below"):
            ok = np.isfinite(x) & np.isfinite(y)
            edge = yl[1] if c["shade"] == "above" else yl[0]
            ax.fill_between(x[ok], y[ok], edge, color=col, alpha=SHADE_ALPHA, lw=0, zorder=shade_z)
        handles.append(Line2D([], [], color=col, ls=ls, lw=1.3,
                              label=_txt(c.get("label") or Path(c["file"]).stem)))
    ax.set_xlim(xl)
    ax.set_ylim(yl)
    return handles


# --------------------------------------------------------------------------- scatter and histogram
def make_plot(rows, out, x=None, y=None, color=None, logx=False, logy=False, logc=False, hist=None,
              bins=30, limits=(), title=None, labels=None, usetex=False, style="diagnostic", width=None,
              legend=None, curves=()):
    """Write a PNG (or PDF/SVG). ``limits`` are Datum objects of the user drawn as lines on axes named after
    them; ``curves`` are read curves (``read_curve``) drawn as labeled lines."""
    if not rows:
        raise ValueError(tr("No points to plot after the selection"))
    if hist:
        check_columns(rows, [hist])
    else:
        check_columns(rows, [x, y, color])
    kind = "hist" if hist else "scatter"
    with drawing(style, usetex, _font_size(style, width, kind)) as plt:
        _state["usetex"] = usetex
        try:
            return _make_plot(plt, rows, out, x, y, color, logx, logy, logc, hist, bins, limits, title, labels,
                              style, width, legend or ("inside" if style == "paper" else "right"), curves, kind)
        finally:
            _state["usetex"] = False


def _make_plot(plt, rows, out, x, y, color, logx, logy, logc, hist, bins, limits, title, labels, style, width,
               legend, curves, kind):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    lab = lambda c: _txt(label_for(c, labels))
    paper = style == "paper"
    fig, ax = plt.subplots(figsize=_figsize(style, width, kind), dpi=130)
    handles = []
    if hist:
        v = [a for a in column(rows, hist) if not math.isnan(a) and (a > 0 or not logx)]
        if not v:
            plt.close(fig)
            raise ValueError(tr("No points to plot after the selection"))
        edges = ([10 ** (math.log10(min(v)) + i * (math.log10(max(v)) - math.log10(min(v)) or 1) / bins)
                  for i in range(bins + 1)] if logx else bins)
        ax.hist(v, bins=edges, color="#2a78d6" if paper else None, histtype="stepfilled" if paper else "bar",
                alpha=0.8 if paper else 1.0)
        ax.set_xlabel(lab(hist))
        ax.set_ylabel(_txt(tr("points")))
        if logx:
            ax.set_xscale("log")
        axes = {hist: "x"}
    else:
        xs, ys = column(rows, x), column(rows, y)
        cs = column(rows, color) if color else None
        keep = [i for i in range(len(xs)) if not (math.isnan(xs[i]) or math.isnan(ys[i]))
                and not (logx and xs[i] <= 0) and not (logy and ys[i] <= 0)]
        if not keep:
            plt.close(fig)
            raise ValueError(tr("No points to plot after the selection"))
        kw = {"s": 5 if paper else 14, "linewidths": 0}
        if cs is not None:
            from matplotlib.colors import LogNorm
            cv = [cs[i] for i in keep]
            fin = [c for c in cv if not math.isnan(c) and (c > 0 or not logc)]
            if logc and fin:
                kw["norm"] = LogNorm(vmin=min(fin), vmax=max(fin))
            sc_ = ax.scatter([xs[i] for i in keep], [ys[i] for i in keep], c=cv, cmap="viridis", **kw)
            cb = fig.colorbar(sc_, ax=ax, label=lab(color), pad=0.02)
            if paper:
                cb.outline.set_linewidth(0.5)
        else:
            ax.scatter([xs[i] for i in keep], [ys[i] for i in keep], color="#2a78d6" if paper else None, **kw)
        ax.set_xlabel(lab(x))
        ax.set_ylabel(lab(y))
        if logx:
            ax.set_xscale("log")
            _log_ticks(ax.xaxis, *ax.get_xlim())
        if logy:
            ax.set_yscale("log")
            _log_ticks(ax.yaxis, *ax.get_ylim())
        axes = {x: "x", y: "y"}
    for d in limits:
        where = axes.get(d.observable)
        if not where or d.target is None:                # a limit given as a curve has no single value
            continue
        line = ax.axvline if where == "x" else ax.axhline
        line(d.target, color="crimson", ls="--", lw=1)
        if d.kind == "gauss":
            span = d.target * (10 ** d.scale - 1) if d.log else d.scale
            lo, hi = (d.target / 10 ** d.scale, d.target + span) if d.log else (d.target - span, d.target + span)
            (ax.axvspan if where == "x" else ax.axhspan)(lo, hi, color="crimson", alpha=0.12, lw=0)
        handles.append(Line2D([], [], color="crimson", ls="--", lw=1, label=_txt(datum_legend(d, labels))))
    if curves:
        handles += _draw_curves(ax, curves, SHADE_Z_POINTS)
    if title and not (paper and title is True):
        ax.set_title(_txt(title), fontsize=None if paper else 10)
    if not paper:
        ax.grid(alpha=0.25)
    fig.tight_layout()
    if handles and (curves or paper):
        _legend(fig, ax, handles, legend, style)
    _save(fig, out)
    plt.close(fig)
    return Path(out)


# --------------------------------------------------------------------------- regions on a plane
# One hue for the regions (darker = closer to the best fit); the edges of the individual data use other
# hues and line styles and are named in the legend, so that color is never the only cue.
REGION_FILL = ["#2a78d6", "#7fb0ea", "#cfe0f6"]            # 1, 2, 3 sigma
REGION_EDGE = "#1f5fae"
REGION_TINT = "#e2ecf9"                                     # the faint 1 sigma region when the levels are lines
EDGE_COLORS = ["#eb6834", "#1baf7a", "#52514e"]
EDGE_STYLES = ["-", "--", "-.", ":"]
INVALID = "#8a8984"
FAILED = "#b5524a"
HB_EXCLUDED = "#5b6fa8"                                     # excluded by HiggsBounds (a veto, see likelihood.py)
ZP_EXCLUDED = "#9a5b8e"                                     # excluded by the Z' searches of Z'-explorer (a veto)
ZP_NO_VERDICT = "#8c7a52"                                   # Z'-explorer gave no verdict (outside its tables, ...)
# the zones without a chi2 or vetoed are filled with a light tint of their color (hatching until 12 Dec 2026)
ZONE_FILL = {INVALID: "#e7e6e2", FAILED: "#f3d4cf", HB_EXCLUDED: "#d9def0", ZP_EXCLUDED: "#eedbea",
             ZP_NO_VERDICT: "#efe8d6"}
ZONE_NAMES = {INVALID: "zone:eft", FAILED: "zone:failed", HB_EXCLUDED: "zone:higgsbounds", ZP_EXCLUDED: "zone:zprime",
              ZP_NO_VERDICT: "zone:zprime_no_verdict"}
INK = "#0b0b0b"
LEVEL_STYLES = ["-", "--", ":"]                           # 1, 2, 3 sigma when the regions are drawn as lines
OVERLAY_COLORS = ["#d1495b", "#00798c", "#edae49", "#30638e"]
ISO_COLORS = ["#7a4f9a", "#8c6d1f", "#2e7d5b", "#3d3d3d"]
ISO_STYLES = ["--", "-.", ":", (0, (5, 1, 1, 1))]


def datum_legend(d, custom=None):
    """Legend text of the edge of a datum: 'obs: within 1 sigma' or 'obs < 1.5 x 10^-13 (90% CL)'."""
    name = label_for(d.observable, custom)
    if d.kind == "gauss":
        return tr("{0}: within 1 sigma", name)
    sign = "<" if d.kind == "upper" else ">"
    what = tr("limit curve") if d.curve is not None else _tick(float(f"{d.target:.3g}"))
    return f"{name} {sign} {what}" + (f" ({100 * d.cl:.4g}% CL)" if d.cl is not None else "")


def _tick(v):
    """1, 20, 500, 2000 as they are; 2 x 10^6 or 10^-9 in mathtext."""
    if v == 0:
        return "0"
    if 1e-3 <= abs(v) < 1e5:
        return f"{v:g}"
    e = math.floor(math.log10(abs(v)) + 1e-9)
    m = round(v / 10 ** e, 6)
    return rf"$10^{{{e}}}$" if m == 1 else rf"${m:g}\times 10^{{{e}}}$"


def _log_ticks(axis, lo, hi):
    """Logarithmic axis: ticks written as 2000 or 2 x 10^6 (not 2e+06); on axes shorter than three decades
    also at 2 and 5 x 10^n."""
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
    if lo <= 0:
        return
    span = math.log10(hi / lo)
    # 2 and 5 x 10^n only where they fit: below three decades, and below two in the paper style (larger type)
    if span < (2 if _state["style"] == "paper" else 3):
        axis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0), numticks=30))
    else:
        axis.set_major_locator(LogLocator(base=10, numticks=30))
        axis.set_minor_locator(LogLocator(base=10, subs=tuple(range(2, 10)), numticks=30))
    axis.set_major_formatter(FuncFormatter(lambda v, _: _tick(v)))
    axis.set_minor_formatter(NullFormatter())


def _ticks_inside(ticks, nodes, log):
    """The ticks between the first and the last node, those at the two ends included: a node at 10^7 may be stored as
    10000000.000000002, which left its tick out of the exported figure."""
    lo, hi = float(min(nodes)), float(max(nodes))
    tol = {"rel_tol": 1e-9} if log else {"rel_tol": 0.0, "abs_tol": 1e-9 * (hi - lo)}
    return [float(v) for v in ticks if lo <= v <= hi or math.isclose(v, lo, **tol) or math.isclose(v, hi, **tol)]


def _zone_border_strip(ax, mtri, X, Y, tri, z, other, color):
    """Fill the half cell between the 0.5 line of z (1 at nodes without chi2 of one kind, 0 elsewhere) and the
    nodes with chi2. The colored regions only fill triangles whose three nodes have chi2, so without this the
    strip would stay white and read as 'excluded'. Triangles that touch a node of the other kind are left to the
    0.5 lines of both kinds."""
    import numpy as np
    T = mtri.Triangulation(X, Y, triangles=tri.triangles)
    T.set_mask(np.asarray(other, bool)[T.triangles].any(axis=1))
    if T.mask.all():
        return None
    return ax.tricontourf(T, z, levels=[1e-9, 0.5], colors=[color], zorder=2)


SMOOTH_N = 320                                             # points per side of the grid of a smooth plane


class _Record:
    """What a smooth plane draws, layer by layer, for ``--export``: the items (JSON) and the arrays they use (NPZ),
    so that a short script (``data/figure_script.py``) draws the same figure without HEPmate."""

    def __init__(self):
        self.items, self.arrays, self.grid, self._seen = [], {}, None, {}
        self.fields = {}

    def arr(self, a):
        """The key of an array (the same array object is stored once; float32 is plenty for a drawing)."""
        import numpy as np
        if id(a) in self._seen:
            return self._seen[id(a)]
        k = f"a{len(self.arrays)}"
        self.arrays[k] = np.asarray(a, dtype=np.float32)
        self._seen[id(a)] = k
        self._keep = getattr(self, "_keep", []) + [a]          # keep the object alive so that its id stays unique
        return k


def _rec(kind, **kw):
    r = _state.get("rec")
    if r is not None:
        for k, v in list(kw.items()):
            if k in ("field", "gx", "gy", "x", "y") and v is not None and not isinstance(v, (str, float, int)):
                kw[k] = r.arr(v)
        r.items.append({"type": kind, **kw})


def _layer(name, field, levels, what, log=False, gx=None, gy=None):
    """Name a field drawn on the plane for --export (STEM.json "fields"), with the levels at which the figure draws
    it: the annotations of the exported script may shade it or place a label in it, only at those levels."""
    r = _state.get("rec")
    if r is not None and field is not None:
        d = {"field": r.arr(field), "levels": [float(v) for v in levels], "log10": bool(log), "what": what}
        if gx is not None:
            d["gx"], d["gy"] = r.arr(gx), r.arr(gy)
        r.fields[name] = d


class _Fine:
    """A fine regular grid over the plane for smooth contours (the paper style): a quantity known at the nodes is
    interpolated with a C1 piecewise-cubic interpolant (scipy's Clough-Tocher) in the unit square of the plot (lin or
    log axes), and a 0/1 zone (EFT not valid, failed, vetoed) linearly and then blurred by half a cell, so that its
    edge keeps its place on straight stretches and loses the corners of the coarse cells. Only the drawing changes:
    the nodes, their chi2 and the reported regions are those of the run."""

    def __init__(self, X, Y, logx, logy, n=SMOOTH_N):
        import numpy as np
        from scipy.spatial import Delaunay, cKDTree
        self.n = n
        ax_ = []
        for V, lg in ((X, logx), (Y, logy)):
            a = np.log10(V) if lg else np.asarray(V, float)
            lo, hi = float(a.min()), float(a.max())
            ax_.append((a, lo, hi if hi > lo else lo + 1.0, lg))
        (ax, xlo, xhi, lx), (ay, ylo, yhi, ly) = ax_
        self.P = np.column_stack([(ax - xlo) / (xhi - xlo), (ay - ylo) / (yhi - ylo)])
        g = np.linspace(0.0, 1.0, n)
        self.GU, self.GV = np.meshgrid(g, g)
        gx, gy = xlo + g * (xhi - xlo), ylo + g * (yhi - ylo)
        self.GX, self.GY = np.meshgrid(10 ** gx if lx else gx, 10 ** gy if ly else gy)
        self.tri = Delaunay(self.P)
        d, _ = cKDTree(self.P).query(self.P, k=2)
        self.cell = float(np.median(d[:, 1])) if len(self.P) > 1 else 0.1

    def field(self, z, ok):
        """z (at the nodes where ok) on the grid, C1. The nodes without a value next to those with one (within 1.5
        cells) take the value of the nearest node with one, so that the field reaches the edge of the zone without
        them (the 0.5 line of ``zone``, half a cell away; the caller masks the zone). Further away: NaN."""
        import numpy as np
        from scipy.interpolate import CloughTocher2DInterpolator
        from scipy.spatial import cKDTree
        ok = np.asarray(ok, bool)
        z = np.asarray(z, float)
        if ok.sum() < 3:
            return np.full(self.GU.shape, np.nan)
        use, zz = ok.copy(), np.where(ok, z, np.nan)
        if (~ok).any():
            d, j = cKDTree(self.P[ok]).query(self.P[~ok])
            near = d <= 1.5 * self.cell
            idx = np.where(~ok)[0][near]
            zz[idx] = z[ok][j[near]]
            use[idx] = True
        try:
            f = CloughTocher2DInterpolator(self.P[use], zz[use])
        except Exception:                                    # all the nodes on a line: nothing to contour
            return np.full(self.GU.shape, np.nan)
        return self._calm(f(self.GU, self.GV))

    def _calm(self, G):
        """A Gaussian of a third of a cell over the interpolated field (NaN kept): the cubic interpolant follows
        the noise of the values at the nodes (a flavio prediction, a minimized chi2) with wiggles smaller than a
        cell, below the resolution of the run."""
        import numpy as np
        from scipy.ndimage import gaussian_filter
        sig = max(0.5, self.cell * self.n / 3.0)
        fin = np.isfinite(G)
        if not fin.any():
            return G
        num = gaussian_filter(np.where(fin, G, 0.0), sig, mode="nearest")
        den = gaussian_filter(fin.astype(float), sig, mode="nearest")
        with np.errstate(invalid="ignore", divide="ignore"):
            out = num / den
        return np.where(fin, out, np.nan)

    def zone(self, ind):
        """A 0/1 quantity at the nodes as a smooth 0..1 field on the grid (its edge is the 0.5 line)."""
        import numpy as np
        from scipy.interpolate import LinearNDInterpolator
        from scipy.ndimage import gaussian_filter
        m = LinearNDInterpolator(self.tri, np.asarray(ind, float), fill_value=0.0)(self.GU, self.GV)
        return gaussian_filter(np.nan_to_num(m), sigma=max(1.0, 0.5 * self.cell * self.n), mode="nearest")


def iso_levels(values, log, n=5):
    """Automatic levels of an iso-line: whole decades on a log scale (1, 2, 5 x 10^n if the values span less
    than two decades), round numbers otherwise; strictly inside the range of the values, at most ~6."""
    import numpy as np
    from matplotlib.ticker import MaxNLocator
    v = np.asarray(values, float)
    v = v[np.isfinite(v) & ((v > 0) if log else True)]
    if len(v) < 3 or v.min() == v.max():
        return []
    lo, hi = float(v.min()), float(v.max())
    if log:
        e0, e1 = math.floor(math.log10(lo)), math.ceil(math.log10(hi))
        subs = (1.0,) if math.log10(hi / lo) >= 2 else (1.0, 2.0, 5.0)
        out = [m * 10.0 ** e for e in range(e0, e1 + 1) for m in subs if lo < m * 10.0 ** e < hi]
        step = max(1, math.ceil(len(out) / 6))
        return out[::step]
    return [float(x) for x in MaxNLocator(n).tick_values(lo, hi) if lo < x < hi]


def _iso_is_log(values, levels):
    import numpy as np
    v = np.asarray(values, float)
    v = v[np.isfinite(v)]
    if len(v) == 0 or v.min() <= 0 or (levels and min(levels) <= 0):
        return False
    return v.max() / v.min() >= 100


def _label_spots(ax, cs, k):
    """Where to write the labels of the iso-lines of family k: on each level, the point of its longest piece at a
    height (or, for a mostly horizontal line, at an abscissa) of the axes that depends on k, so that the labels of
    two families do not fall on top of each other (matplotlib puts them all at the middle)."""
    import numpy as np
    target = (0.62, 0.30, 0.46, 0.20)[k % 4]
    to_axes = ax.transData + ax.transAxes.inverted()
    spots = []
    for segs in getattr(cs, "allsegs", []):
        segs = [g for g in segs if len(g) > 2]
        if not segs:
            continue
        g = max(segs, key=len)
        try:
            f = to_axes.transform(g)
        except Exception:
            return None
        ok = np.all(np.isfinite(f), axis=1)
        if not ok.any():
            continue
        f, g = f[ok], g[ok]
        c = 1 if np.ptp(f[:, 1]) >= np.ptp(f[:, 0]) else 0
        lo, hi = float(f[:, c].min()), float(f[:, c].max())
        if hi - lo < 0.3:
            # a short piece: a label written along it would cut most of it away; it stays unlabeled
            continue
        t = min(max(target, lo + 0.12, 0.15), hi - 0.12, 0.85)
        i = int(np.argmin(np.abs(f[:, c] - t)))
        spots.append((float(g[i, 0]), float(g[i, 1])))
    return spots


def _upright(texts):
    """The labels of iso-lines read the same way: a near-vertical one from bottom to top (matplotlib turns each by the
    direction of its piece of line, so that two neighbors can read in opposite senses), and a thin white halo, so
    that a line of another family that crosses a label does not cut it."""
    from matplotlib import patheffects
    for t in texts or []:
        r = (t.get_rotation() + 180.0) % 360.0 - 180.0
        if r < -80.0:
            r += 180.0
        elif r > 100.0:
            r -= 180.0
        t.set_rotation(r)
        t.set_zorder(6)
        t.set_path_effects([patheffects.withStroke(linewidth=2.2, foreground="white")])


def _write_labels(ax):
    """The labels of the iso-lines of the axes, once the layout of the figure is fixed."""
    for write in ax.__dict__.pop("_hepmate_labels", []):
        write()


def _draw_iso(ax, mtri, X, Y, tri, iso, k, labels, report, fine=None):
    """Labeled iso-lines of a column stored at the nodes (an observable, a mass, a coupling)."""
    import numpy as np
    from matplotlib.lines import Line2D
    V = np.array(iso["values"], float)
    log = _iso_is_log(V, iso["levels"])
    lv = list(iso["levels"]) if iso["levels"] else iso_levels(V, log)
    fin = np.isfinite(V) & ((V > 0) if log else True)
    entry = {"column": iso["column"], "levels": lv, "log": bool(log)}
    Z = np.where(fin, np.log10(np.where(fin, V, 1.0)) if log else V, 0.0)
    lz = [math.log10(x) if log else x for x in lv if (x > 0 or not log)]
    zmin, zmax = (float(Z[fin].min()), float(Z[fin].max())) if fin.sum() else (0.0, 0.0)
    lz_in = sorted(z for z in lz if zmin < z < zmax)
    if fin.sum() < 3 or not lz_in:
        entry["drawn"] = False
        report.setdefault("iso", []).append(entry)
        return None
    col, ls = ISO_COLORS[k % len(ISO_COLORS)], ISO_STYLES[k % len(ISO_STYLES)]
    if fine is not None:
        GZ = fine.field(Z, fin)
        if (~fin).any():
            GZ = np.where(fine.zone(~fin) > 0.5, np.nan, GZ)
        cs = ax.contour(fine.GX, fine.GY, GZ, levels=lz_in, colors=[col], linestyles=[ls], linewidths=0.9, zorder=3.5)
        iso_rec = {"field": GZ, "levels": lz_in, "color": col, "ls": ls, "lw": 0.9,
                   "texts": [_tick(10 ** z if log else z) for z in lz_in], "what": iso["column"]}
        _layer(f"iso:{iso['column']}", GZ, lz_in, iso["column"], log=log)
    else:
        T = mtri.Triangulation(X, Y, triangles=tri.triangles)
        T.set_mask((~fin)[T.triangles].any(axis=1))
        cs = ax.tricontour(T, Z, levels=lz_in, colors=[col], linestyles=[ls], linewidths=0.9, zorder=3.5)
    fs = 8 if _state["style"] == "paper" else 7
    spots = _label_spots(ax, cs, k)
    if fine is not None:
        _rec("iso", spots=spots or [], fontsize=fs, **iso_rec)
    if spots is None or spots:
        # written after the layout (_write_labels): the gap cut in the line under a label is measured in pixels
        kw = {} if spots is None else {"manual": spots}
        fmt = (lambda z: _tick(10 ** z)) if log else _tick
        ax.__dict__.setdefault("_hepmate_labels", []).append(
            lambda: _upright(ax.clabel(cs, fmt=fmt, fontsize=fs, inline=True, inline_spacing=2, **kw)))
    entry["drawn"] = True
    entry["levels"] = [float(10 ** z if log else z) for z in lz_in]
    report.setdefault("iso", []).append(entry)
    return Line2D([], [], color=col, ls=ls, lw=0.9, label=_txt(iso.get("label") or label_for(iso["column"], labels)))


def _level_lines(ax, mtri, pts, chi2_ref, levels, color, lw=1.3, alpha=1.0, smooth=False, name=None):
    """The 1, 2, 3 sigma contours of a set of nodes as lines (solid, dashed, dotted)."""
    import numpy as np
    X, Y = np.array(pts["x"], float), np.array(pts["y"], float)
    C = np.array(pts["chi2"], float)
    if len(X) < 3 or not np.isfinite(C).any():
        return 0
    c0 = float(np.nanmin(C)) if chi2_ref is None else float(chi2_ref)
    D = C - c0
    if smooth:
        fine = _Fine(X, Y, pts.get("logx"), pts.get("logy"))
        ok = np.isfinite(D)
        GD = fine.field(D, ok)
        if (~ok).any():
            GD = np.where(fine.zone(~ok) > 0.5, np.nan, GD)
        if not np.isfinite(GD).any():
            return 0
        use = [(v, LEVEL_STYLES[k % 3]) for k, v in enumerate(sorted(levels.values()))
               if np.nanmin(GD) < v < np.nanmax(GD)]
        for v, ls in use:
            ax.contour(fine.GX, fine.GY, GD, levels=[v], colors=[color], linestyles=[ls], linewidths=lw, alpha=alpha,
                       zorder=3.2)
            _rec("lines", field=GD, gx=fine.GX, gy=fine.GY, levels=[v], color=color, ls=ls, lw=lw, z=3.2,
                 what="overlay")
        if name:
            _layer(f"overlay:{name}", GD, [v for v, _ in use], f"Δχ² of the profile {name}", gx=fine.GX, gy=fine.GY)
        return len(use)
    tri = mtri.Triangulation(np.array(pts["u"], float), np.array(pts["v"], float))
    T = mtri.Triangulation(X, Y, triangles=tri.triangles)
    T.set_mask((~np.isfinite(D))[T.triangles].any(axis=1))
    if T.mask.all():                     # no triangle has chi2 at its three corners: nothing to contour
        return 0
    Dz = np.where(np.isfinite(D), np.clip(D, -1e6, 1e6), 1e6)
    lv = sorted(levels.values())
    fin = D[np.isfinite(D)]
    use = [(v, LEVEL_STYLES[k % 3]) for k, v in enumerate(lv) if fin.min() < v < fin.max()]
    for v, ls in use:
        ax.tricontour(T, Dz, levels=[v], colors=[color], linestyles=[ls], linewidths=lw, alpha=alpha, zorder=3.2)
    return len(use)


def make_plane_plot(pts, out, data=(), best=None, chi2_ref=None, levels=None, labels=None, title=None,
                    usetex=False, show_edges=True, show_nodes=False, min_mass=None, style="diagnostic", width=None,
                    legend=None, fill=None, iso=(), marks=(), overlays=(), curves=(), label=None, report=None,
                    smooth=None, export=None, provenance=None):
    """Regions of a plane from scattered points (``profile.points`` or ``profile.binned``).

    Filled: chi2 - chi2_ref below the Δχ² of 1, 2 and 3 sigma for two parameters (outside, the model is
    excluded at that level); with ``fill=False`` the same contours as solid, dashed and dotted lines (the default of
    the paper style; ``fill=None`` lets the style decide). Light gray: where the EFT is not valid (no chi2); light
    red, blue, purple: where the chain failed, HiggsBounds or the Z' searches veto. ``smooth`` (default: the paper
    style) draws every contour from a fine grid (``_Fine``) instead of the triangles of the nodes. Lines: where each datum of the user alone sits at its edge
    (+-1 sigma, or the limit). Star: best fit. The points are triangulated in the unit square of the plane, so
    the refined nodes of an adaptive profile are used as they are.

    Layers: ``iso`` [{'column', 'levels' (None: automatic), 'values' (one per point), 'label'}] labeled
    iso-lines of a column; ``marks`` [{'name', 'x', 'y', 'label'}] named points; ``overlays`` [{'label', 'pts',
    'chi2_ref'}] the contours of other profiles of the same plane, as lines; ``curves`` curves of the user
    (``read_curve``). ``report`` (a dict) receives what each layer drew.
    Returns the path and the edges of the data."""
    import matplotlib.tri as mtri  # noqa: F401  (imported inside the style context below)
    from . import likelihood as lk
    levels = dict(levels or lk.levels(2))
    report = {} if report is None else report
    import numpy as np
    X, Y = np.array(pts["x"], float), np.array(pts["y"], float)
    C = np.array(pts["chi2"], float)
    if len(X) < 3 or not np.isfinite(C).any():
        raise ValueError(tr("No points to plot after the selection"))
    fill = (style != "paper") if fill is None else bool(fill)
    smooth = (style == "paper") if smooth is None else bool(smooth)
    report["fill"], report["smooth"] = fill, smooth
    if export is not None:
        _state["rec"] = _Record()
    with drawing(style, usetex, _font_size(style, width, "plane")) as plt:
        _state["usetex"] = usetex
        try:
            res = _plane(plt, pts, out, data, best, chi2_ref, levels, labels, title, show_edges, show_nodes,
                         min_mass, style, width, legend or ("below" if style == "paper" else "right"), fill, iso,
                         marks, overlays, curves, label, report, smooth)
            if export is not None:
                report["export"] = write_export(_state["rec"], export, style, usetex,
                                                _font_size(style, width, "plane"), provenance)
                if getattr(_state["rec"], "kept", None):
                    report["export_kept"] = _state["rec"].kept
            return res
        finally:
            _state["usetex"] = False
            _state["rec"] = None


def _zone(ax, mtri, X, Y, tri, ind, other, color, ls, fine, edge=None):
    """A zone of nodes without chi2 or vetoed (ind = 1 there), filled with a light tint and edged with a line.
    ``edge``: a quantity at the nodes whose zero is the edge of the zone (log10 of Z'-explorer's S_max, NaN where it
    has none): in the smooth drawing the edge is then its contour, interpolated as the chi2 is, and not the half-way
    line between the nodes on both sides, which follows the cells of the grid (15 Dec 2026: an agent redrew such a
    staircase of a B-L plane by hand)."""
    import numpy as np
    have = edge is not None and np.isfinite(edge).sum() >= 3
    if fine is not None:
        G = fine.zone(ind)
        if have:
            L = fine.field(edge, np.isfinite(edge))
            G = np.where(np.isfinite(L), np.clip(0.5 + L, 0.0, 1.5), G)    # the 0.5 line is S_max = 1
        if np.nanmax(G) > 0.5:
            ax.contourf(fine.GX, fine.GY, G, levels=[0.5, 2.0], colors=[ZONE_FILL[color]], zorder=2)
            ax.contour(fine.GX, fine.GY, G, levels=[0.5], colors=[color], linewidths=0.8, linestyles=[ls], zorder=3)
        return G
    # the drawing without smoothing (--no-smooth) keeps the zone of the nodes: its regions fill whole triangles
    Tz = mtri.Triangulation(X, Y, triangles=tri.triangles)
    ax.tricontourf(Tz, ind, levels=[0.5, 1.5], colors=[ZONE_FILL[color]], zorder=2)
    _zone_border_strip(ax, mtri, X, Y, tri, ind, other, ZONE_FILL[color])
    ax.tricontour(Tz, ind, levels=[0.5], colors=[color], linewidths=1.0, linestyles=[ls], zorder=3)
    return None


def _plane(plt, pts, out, data, best, chi2_ref, levels, labels, title, show_edges, show_nodes, min_mass, style,
           width, legend, fill, iso, marks, overlays, curves, label, report, smooth=False):
    import matplotlib.tri as mtri
    import numpy as np
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    paper = style == "paper"
    X, Y = np.array(pts["x"], float), np.array(pts["y"], float)
    C = np.array(pts["chi2"], float)
    failed = np.array(pts.get("failed") or [0.0] * len(X), float)
    # the chi2 of a node without a verdict of the Z' searches is not drawn: the node is in a zone of its own
    nov0 = np.array(pts.get("zp_no_verdict") or [0.0] * len(X), float)
    C = np.where((nov0 > 0) & (failed == 0), np.nan, C)
    c0 = float(np.nanmin(C)) if chi2_ref is None else float(chi2_ref)
    D = C - c0
    tri = mtri.Triangulation(np.array(pts["u"], float), np.array(pts["v"], float))
    T = mtri.Triangulation(X, Y, triangles=tri.triangles)
    bad = ~np.isfinite(D)
    T.set_mask(bad[T.triangles].any(axis=1))
    Dz = np.where(np.isfinite(D), np.clip(D, -1e6, 1e6), 1e6)
    fig, ax = plt.subplots(figsize=_figsize(style, width, "plane"), dpi=140)
    handles = []
    lv_sorted = sorted(levels.items(), key=lambda kv: kv[1])
    fin = D[np.isfinite(D)]
    report["regions"] = "contoured"
    nodes_only = bool(bad[T.triangles].any(axis=1).all())
    fine = _Fine(X, Y, pts.get("logx"), pts.get("logy")) if smooth and not nodes_only else None
    if _state.get("rec") is not None:
        if fine is None:
            raise ValueError(tr("--export needs the smooth drawing of the regions (leave out --no-smooth; a plane with "
                                "too few nodes with chi2 cannot be exported)"))
        _state["rec"].grid = (_state["rec"].arr(fine.GX), _state["rec"].arr(fine.GY))
    # the zones without chi2, vetoed or without a verdict, by priority: failed > HiggsBounds > Z' searches >
    # no verdict of the Z' searches > EFT not valid
    valid = np.array(pts.get("eft_valid") or [1.0] * len(X), float)
    hbx = np.array(pts.get("hb_excluded") or [0.0] * len(X), float)
    hbx = np.where(failed > 0, 0.0, hbx)
    zpx = np.array(pts.get("zp_excluded") or [0.0] * len(X), float)
    zpx = np.where((failed > 0) | (hbx > 0), 0.0, zpx)
    # no verdict of Z'-explorer (e.g. above the mass range of its tables): not allowed by the searches either
    zpn = np.array(pts.get("zp_no_verdict") or [0.0] * len(X), float)
    zpn = np.where((failed > 0) | (hbx > 0) | (zpx > 0), 0.0, zpn)
    valid = np.where((failed > 0) | (hbx > 0) | (zpx > 0) | (zpn > 0), 1.0, valid)  # not outside the EFT either
    # the edge of the zone of the Z' searches: log10 S_max where Z'-explorer gave a verdict (NaN elsewhere)
    obs = pts.get("obs") or {}
    zp_edge = None
    if "zp_smax" in obs and "zp_allowed" in obs:
        Sm, al = np.array(obs["zp_smax"], float), np.array(obs["zp_allowed"], float)
        use = np.isfinite(Sm) & (Sm > 0) & np.isfinite(al) & (failed == 0) & (hbx == 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            zp_edge = np.where(use, np.log10(np.where(use, Sm, 1.0)), np.nan)
    zones = [(1.0 - valid, (failed > 0) | (hbx > 0) | (zpx > 0) | (zpn > 0), INVALID, "-",
              _txt(tr("EFT not valid")) + (rf" ($m_{{\mathrm{{new}}}} < {min_mass:g}$ GeV)" if min_mass else "")),
             (zpn, (failed > 0) | (hbx > 0) | (zpx > 0) | (valid < 1), ZP_NO_VERDICT, (0, (1, 1.5)),
              _txt(tr("no verdict of the Z' searches"))),
             (zpx, (failed > 0) | (hbx > 0) | (zpn > 0) | (valid < 1), ZP_EXCLUDED, "-.",
              _txt(tr("excluded by the Z' searches"))),
             (hbx, (failed > 0) | (valid < 1), HB_EXCLUDED, "--", _txt(tr("excluded by HiggsBounds"))),
             (failed, valid < 1, FAILED, ":", _txt(tr("no result (the chain failed)")))]
    blocked = None
    zone_handles = []
    for ind, other, color, ls, txt in zones:
        if not ind.any():
            continue
        G = _zone(ax, mtri, X, Y, tri, ind, other, color, ls, fine, zp_edge if color == ZP_EXCLUDED else None)
        if G is not None:
            blocked = G if blocked is None else np.maximum(blocked, G)
            if np.nanmax(G) > 0.5:
                _rec("zone", field=G, fill=ZONE_FILL[color], edge=color, ls=ls, label=txt)
                _layer(ZONE_NAMES[color], G, [0.5], txt)
        zone_handles.insert(0, Patch(facecolor=ZONE_FILL[color], edgecolor=color, lw=0.8, ls=ls, label=txt))
    # a chi2 that does not vary (a profile of vetoes only): the allowed region is everything outside the zones
    flat = fin.size > 0 and float(fin.max() - fin.min()) == 0.0
    if fine is not None:
        GD = fine.field(D, np.isfinite(D))
        if flat:            # not extended from the nodes with chi2 (1.5 cells): up to the edges of the zones
            GD = np.zeros_like(fine.GX)
        if blocked is not None:
            GD = np.where(blocked > 0.5, np.nan, GD)
        _layer("chi2", GD, [v for _, v in sorted(levels.items(), key=lambda kv: kv[1])],
               "Δχ² of this profile (relative to its minimum)")
    lw_lines = 1.1 if paper else 1.4
    if nodes_only:
        # no triangle has chi2 at its three corners (e.g. one column of nodes between vetoed or failed ones):
        # the nodes with chi2 are drawn as squares in the color of their band, nothing is contoured
        report["regions"] = "nodes_only"
        ok = np.isfinite(D)
        band = np.searchsorted([v for _, v in lv_sorted], D[ok], side="left")
        cols = [REGION_FILL[b] if b < len(lv_sorted) else "white" for b in band]
        ax.scatter(X[ok], Y[ok], s=40 if paper else 60, marker="s", c=cols, edgecolors=REGION_EDGE, linewidths=0.8,
                   zorder=4)
        lo = -np.inf
        for k, (name, v) in enumerate(lv_sorted):
            if ((fin > lo) & (fin <= v)).any():
                handles.append(Line2D([], [], marker="s", ls="", ms=7, mfc=REGION_FILL[k], mec=REGION_EDGE,
                                      label=rf"$\Delta\chi^2 < {v:.2f}$ ({_sigma(name)})"))
            lo = v
        handles.append(Line2D([], [], ls="", label=_txt(tr("(too few nodes with chi2 to draw the regions)"))))
    elif fill:
        bounds = [min(-1e-9, float(np.nanmin(D)) - 1)] + [v for _, v in lv_sorted]
        if fine is not None:
            ax.contourf(fine.GX, fine.GY, GD, levels=bounds, colors=REGION_FILL[:len(lv_sorted)], zorder=1)
            ax.contour(fine.GX, fine.GY, GD, levels=[v for _, v in lv_sorted], colors=[REGION_EDGE],
                       linewidths=0.6 if paper else 0.8, zorder=2)
            _rec("regions", field=GD, bounds=bounds, colors=REGION_FILL[:len(lv_sorted)], edge=REGION_EDGE,
                 lw=0.6 if paper else 0.8)
        else:
            ax.tricontourf(T, Dz, levels=bounds, colors=REGION_FILL[:len(lv_sorted)], zorder=1)
            ax.tricontour(T, Dz, levels=[v for _, v in lv_sorted], colors=[REGION_EDGE],
                          linewidths=0.6 if paper else 0.8, zorder=2)
        lo = -np.inf
        for k, (name, v) in enumerate(lv_sorted):
            # a band with no node in it is left out of the legend (e.g. nothing between 2 and 3 sigma)
            if ((fin > lo) & (fin <= v)).any():
                handles.append(Patch(facecolor=REGION_FILL[k], edgecolor=REGION_EDGE, lw=0.8,
                                     label=_txt(tr("allowed (only vetoes, no chi2)")) if flat else
                                     rf"$\Delta\chi^2 < {v:.2f}$ ({_sigma(name)})"))
            lo = v
        if (fin > lv_sorted[-1][1]).any():
            handles.append(Patch(facecolor="white", edgecolor=INVALID, lw=0.8,
                                 label=_txt(_sigma(tr("excluded at more than {0}", lv_sorted[-1][0])))))
    else:
        # the 1, 2, 3 sigma contours as lines (solid, dashed, dotted), named by their Δχ² unless other profiles
        # are drawn too (then the line styles are named once, below)
        # a faint tint inside the first level (1 sigma), so that the side the data prefer is seen at once
        v1 = lv_sorted[0][1]
        if fine is not None:
            if np.isfinite(GD).any() and np.nanmin(GD) < v1:
                ax.contourf(fine.GX, fine.GY, GD, levels=[min(-1e-9, float(np.nanmin(GD)) - 1), v1],
                            colors=[REGION_TINT], zorder=1)
                _rec("tint", field=GD, bounds=[min(-1e-9, float(np.nanmin(GD)) - 1), v1], color=REGION_TINT)
        elif fin.min() < v1:
            ax.tricontourf(T, Dz, levels=[min(-1e-9, float(np.nanmin(D)) - 1), v1], colors=[REGION_TINT], zorder=1)
        if fine is not None:
            use = [(k, name, v) for k, (name, v) in enumerate(lv_sorted)
                   if np.isfinite(GD).any() and np.nanmin(GD) < v < np.nanmax(GD)]
            for k, name, v in use:
                ax.contour(fine.GX, fine.GY, GD, levels=[v], colors=[REGION_EDGE], linestyles=[LEVEL_STYLES[k % 3]],
                           linewidths=lw_lines, zorder=3.2)
                _rec("lines", field=GD, levels=[v], color=REGION_EDGE, ls=LEVEL_STYLES[k % 3], lw=lw_lines, z=3.2,
                     what=f"Δχ² = {v:.2f} ({name})")
            n = len(use)
        else:
            n = _level_lines(ax, mtri, {**pts, "chi2": list(C)}, c0, levels, REGION_EDGE, lw=lw_lines)
            use = [(k, name, v) for k, (name, v) in enumerate(lv_sorted) if fin.min() < v < fin.max()]
        if n and overlays:
            handles.append(Line2D([], [], color=REGION_EDGE, lw=lw_lines, label=_txt(label or tr("this run"))))
        elif n:
            for k, name, v in use:
                if k == 0:
                    handles.append(Patch(facecolor=REGION_TINT, edgecolor=REGION_EDGE, lw=lw_lines,
                                         label=rf"$\Delta\chi^2 < {v:.2f}$ ({_sigma(name)})"))
                else:
                    handles.append(Line2D([], [], color=REGION_EDGE, lw=lw_lines, ls=LEVEL_STYLES[k % 3],
                                          label=rf"$\Delta\chi^2 = {v:.2f}$ ({_sigma(name)})"))
        elif flat and not overlays:                  # no level line: the tint is the region the vetoes allow
            handles.append(Patch(facecolor=REGION_TINT, edgecolor=REGION_EDGE, lw=lw_lines,
                                 label=_txt(tr("allowed (only vetoes, no chi2)"))))
    handles += zone_handles
    drawn = []
    if show_edges:
        for k, d in enumerate(data):
            if k >= len(pts.get("raw") or []):
                break
            R = np.array(pts["raw"][k], float)
            ok = np.isfinite(R)
            if not ok.any():
                continue
            lo, hi = float(R[ok].min()), float(R[ok].max())
            lv = [v for v in d.levels if lo < v < hi]
            col, ls = EDGE_COLORS[k % len(EDGE_COLORS)], EDGE_STYLES[k % len(EDGE_STYLES)]
            if lv:
                lw = 1.1 if paper else 1.6
                if fine is not None:
                    GR = fine.field(R, ok)
                    if (~ok).any():
                        GR = np.where(fine.zone(~ok) > 0.5, np.nan, GR)
                    ax.contour(fine.GX, fine.GY, GR, levels=lv, colors=[col], linestyles=[ls], linewidths=lw, zorder=3)
                    _rec("lines", field=GR, levels=lv, color=col, ls=ls, lw=lw, z=3, what=d.observable)
                    _layer(f"edge:{d.observable}", GR, lv, f"{d.observable} (an edge of the data)")
                else:
                    Tr = mtri.Triangulation(X, Y, triangles=tri.triangles)
                    Tr.set_mask((~ok)[Tr.triangles].any(axis=1))
                    Rz = np.where(ok, R, 0.0)
                    ax.tricontour(Tr, Rz, levels=lv, colors=[col], linestyles=[ls], linewidths=lw, zorder=3)
                handles.append(Line2D([], [], color=col, ls=ls, lw=lw, label=_txt(datum_legend(d, labels))))
                drawn.append({"observable": d.observable, "edge": "drawn"})
            else:
                inside = (lo >= -1.0 and hi <= 1.0) if d.kind == "gauss" else hi <= 0.0
                drawn.append({"observable": d.observable, "edge": "inside_everywhere" if inside else "outside_everywhere"})
    # other profiles of the same plane: their contours as lines, one color each
    report["overlays"] = []
    for k, ov in enumerate(overlays):
        col = OVERLAY_COLORS[k % len(OVERLAY_COLORS)]
        n = _level_lines(ax, mtri, ov["pts"], ov.get("chi2_ref"), levels, col, lw=1.0 if paper else 1.3,
                         smooth=fine is not None, name=ov["label"])
        report["overlays"].append({"label": ov["label"], "levels_drawn": n})
        if n:
            handles.append(Line2D([], [], color=col, lw=1.0 if paper else 1.3, label=_txt(ov["label"])))
    if overlays:
        for k, (name, _) in enumerate(lv_sorted):
            handles.append(Line2D([], [], color="#52514e", lw=1.0, ls=LEVEL_STYLES[k % 3], label=_sigma(name)))
    # the scales and limits of the axes before the iso-lines: their labels are placed in fractions of the axes
    for which, lg in (("x", pts.get("logx")), ("y", pts.get("logy"))):
        if lg:
            (ax.set_xscale if which == "x" else ax.set_yscale)("log")
    ax.set_xlim(X.min(), X.max())
    ax.set_ylim(Y.min(), Y.max())
    for k, it in enumerate(iso):
        h = _draw_iso(ax, mtri, X, Y, tri, it, k, labels, report, fine)
        if h is not None:
            handles.append(h)
    if show_nodes:
        ax.plot(X, Y, ".", ms=1.5, color=INK, alpha=0.35, zorder=4)
    if best is not None:
        ax.plot([best[0]], [best[1]], marker="*", ms=10 if paper else 13, mfc="white", mec=INK, mew=1.0, ls="none",
                zorder=5, clip_on=False)
        _rec("best", x=float(best[0]), y=float(best[1]), color=INK)
        cb = float(best[2]) if len(best) > 2 and best[2] is not None else c0
        handles.append(Line2D([], [], marker="*", ms=9 if paper else 11, mfc="white", mec=INK, mew=1.0, ls="none",
                              label=_txt(tr("best fit")) + rf" ($\chi^2 = {cb:.3g}$)"))
    for which, lg, v in (("x", pts.get("logx"), X), ("y", pts.get("logy"), Y)):
        if lg:
            (ax.set_xscale if which == "x" else ax.set_yscale)("log")
            _log_ticks(ax.xaxis if which == "x" else ax.yaxis, float(v.min()), float(v.max()))
    ax.set_xlim(X.min(), X.max())
    ax.set_ylim(Y.min(), Y.max())
    report["marks"] = []
    for m in marks:
        inside = bool(X.min() <= m["x"] <= X.max() and Y.min() <= m["y"] <= Y.max())
        report["marks"].append({"name": m["name"], "x": m["x"], "y": m["y"], "inside": inside})
        if not inside:
            continue
        ax.plot([m["x"]], [m["y"]], marker="D", ms=4.5 if paper else 5.5, mfc=INK, mec="white", mew=0.6,
                ls="none", zorder=5.5)
        _rec("mark", x=float(m["x"]), y=float(m["y"]), text=_txt(m.get("label") or m["name"]), color=INK)
        ax.annotate(_txt(m.get("label") or m["name"]), (m["x"], m["y"]), xytext=(4, 3), textcoords="offset points",
                    fontsize=8, color=INK, zorder=5.5)
    if curves:
        handles += _draw_curves(ax, curves)
    ax.set_xlabel(_txt(label_for(pts["xname"], labels)), color=INK)
    ax.set_ylabel(_txt(label_for(pts["yname"], labels)), color=INK)
    if title:
        ax.set_title(_txt(title), fontsize=None if paper else 9, color=INK if paper else "#52514e")
    if not paper:
        ax.grid(alpha=0.2, lw=0.5)
        for sp in ax.spines.values():
            sp.set_color(INVALID)
    fig.tight_layout()
    _write_labels(ax)
    _legend(fig, ax, handles, legend, style)
    r = _state.get("rec")
    if r is not None:
        xt, yt = (_ticks_inside(ax.get_xticks(), X, pts.get("logx")), _ticks_inside(ax.get_yticks(), Y, pts.get("logy")))
        r.axes = {"figsize": list(fig.get_size_inches()), "xlabel": ax.get_xlabel(), "ylabel": ax.get_ylabel(),
                  "title": ax.get_title() or None, "logx": bool(pts.get("logx")), "logy": bool(pts.get("logy")),
                  "xlim": list(ax.get_xlim()), "ylim": list(ax.get_ylim()), "legend": legend,
                  "xticks": xt, "yticks": yt, "xticklabels": [_tick(v) for v in xt], "yticklabels": [_tick(v) for v in yt],
                  "xminor": _ticks_inside(ax.get_xticks(minor=True), X, pts.get("logx")),
                  "yminor": _ticks_inside(ax.get_yticks(minor=True), Y, pts.get("logy"))}
        r.legend = [_handle_spec(h) for h in handles]
    _save(fig, out)
    plt.close(fig)
    return Path(out), drawn


def write_export(rec, stem, style, usetex, size, provenance=None):
    """Write STEM.npz (the arrays), STEM.json (the layers, the named fields that annotations may use, the axes, the
    legend and where the data come from) and STEM.py (the script that draws them, data/figure_script.py; kept when
    it exists, since it may hold edits and annotations: rec.kept), and hepmate.mplstyle next to them if there is
    none yet (the rc settings of the style; every exported figure of the folder uses it). Returns the files
    written."""
    import numpy as np
    from . import __version__
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(stem.with_suffix(".npz"), **rec.arrays)
    spec = {"hepmate": __version__, "made_by": "hepmate plot --export", "grid": {"x": rec.grid[0], "y": rec.grid[1]},
            "items": rec.items, "fields": rec.fields, "axes": rec.axes, "legend": rec.legend,
            "provenance": provenance or {},
            "rule": "Make the figure tell the data well (STEM.py, hepmate.mplstyle): any change of look, and any "
                    "element that helps a reader (text, arrows, callouts, highlights, shading of the fields below "
                    "at their levels, a box, an inset). Every line, region, point and number comes from STEM.npz, "
                    "this file, the model's YAML or the user: no new levels, lines or regions, no smoothing or "
                    "interpolation of your own, no layer left out."}
    stem.with_suffix(".json").write_text(json.dumps(spec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    files = [stem.with_suffix(x) for x in (".npz", ".json")]
    py = stem.with_suffix(".py")
    if py.exists():
        # a script already there may hold edits and annotations: it stays, and draws the new data
        rec.kept = [str(py)]
    else:
        script = (Path(__file__).parent / "data" / "figure_script.py").read_text(encoding="utf-8")
        py.write_text(script.replace("__STEM__", stem.name), encoding="utf-8")
        files.append(py)
    mpl = stem.parent / "hepmate.mplstyle"
    if not mpl.exists():
        lines = ["# Style of the figures exported by hepmate plot --export (edit freely: every STEM.py of this folder",
                 "# uses it). From the " + style + " style of HEPmate."]
        for k, v in _rc(style, usetex, size).items():
            if isinstance(v, (list, tuple)):
                v = ", ".join(map(str, v))
            lines.append(f"{k}: {v}")
        mpl.write_text("\n".join(lines) + "\n", encoding="utf-8")
        files.append(mpl)
    return [str(f) for f in files]


def _handle_spec(h):
    """A legend entry as data (for --export)."""
    from matplotlib.colors import to_hex
    from matplotlib.patches import Patch
    if isinstance(h, Patch):
        return {"kind": "patch", "facecolor": to_hex(h.get_facecolor(), keep_alpha=True),
                "edgecolor": to_hex(h.get_edgecolor(), keep_alpha=True), "lw": h.get_linewidth(),
                "ls": h.get_linestyle() if isinstance(h.get_linestyle(), str) else "-", "label": h.get_label()}
    ls = h.get_linestyle()
    return {"kind": "line", "color": to_hex(h.get_color(), keep_alpha=True), "ls": ls if isinstance(ls, str) else "-",
            "lw": h.get_linewidth(), "marker": h.get_marker() if h.get_marker() not in (None, "None") else None,
            "ms": h.get_markersize(), "mfc": to_hex(h.get_markerfacecolor(), keep_alpha=True),
            "mec": to_hex(h.get_markeredgecolor(), keep_alpha=True), "label": h.get_label()}


# --------------------------------------------------------------------------- corner plot of a profile likelihood
EMPTY = "#efefec"                                          # a bin without points: says nothing about the model
NOCHI2 = "#ecd8d2"                                         # a bin with points but no chi2 (hatched until 12 Dec 2026)


def _edges(p, bins):
    import numpy as np
    if p["log"]:
        return np.logspace(math.log10(p["lo"]), math.log10(p["hi"]), bins + 1)
    return np.linspace(p["lo"], p["hi"], bins + 1)


def make_corner(grid, out, labels=None, title=None, usetex=False, style="diagnostic", width=None, legend=None,
                show_best=True, report=None):
    """Corner plot of the profile likelihood of N parameters (``profile.corner_grid``).

    Diagonal: Δχ² profiled over the other parameters (the lowest χ² of the points in each bin), with the
    levels of one parameter (1, 4, 9 for 1, 2, 3 sigma). Below it: each pair of parameters with the lowest χ²
    per cell and the regions of two parameters (2.30, 6.18, 11.83). Light gray cells have no point; rose-tinted
    cells have points but no χ² (EFT not valid or the chain failed). Nothing is interpolated: with points from a
    coarse sampling, the lowest χ² of a bin is above the true profile and the regions come out smaller."""
    n = len(grid["params"])
    if n < 2:
        raise ValueError(tr("A corner plot needs at least two parameters"))
    if grid["ref"] is None:
        raise ValueError(tr("No point with chi2 in this selection"))
    report = {} if report is None else report
    size = _font_size(style, width, "corner") if style == "paper" else 9
    with drawing(style, usetex, size) as plt:
        _state["usetex"] = usetex
        try:
            return _corner(plt, grid, out, labels, title, style, width, legend, show_best, report)
        finally:
            _state["usetex"] = False


def _corner(plt, grid, out, labels, title, style, width, legend, show_best, report):
    import numpy as np
    from matplotlib.collections import PatchCollection
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle
    from matplotlib.ticker import MaxNLocator
    from . import likelihood as lk
    paper = style == "paper"
    P = grid["params"]
    n, bins = len(P), grid["bins"]
    lv1 = sorted(lk.levels(1).items(), key=lambda kv: kv[1])
    lv2 = sorted(lk.levels(2).items(), key=lambda kv: kv[1])
    if paper:
        w = width_inches(width, "double")
        figsize = (w, w)
    else:
        s = min(10.0, 2.4 * n + 1.2)
        figsize = (s, s)
    fig, axes = plt.subplots(n, n, figsize=figsize, dpi=130, squeeze=False)
    cmap = ListedColormap(REGION_FILL[:len(lv2)] + ["white"])
    norm = BoundaryNorm(list(range(len(lv2) + 2)), cmap.N)
    best = grid["best"] if show_best else None
    ytop = 1.25 * lv1[-1][1]
    bands_seen, any_empty, any_nochi2 = set(), False, False
    lab = lambda name: _txt(label_for(name, labels))
    for i in range(n):
        for j in range(n):
            ax = axes[i][j]
            if j > i:
                ax.set_axis_off()
                continue
            pj, pi = P[j], P[i]
            ex = _edges(pj, bins)
            if i == j:
                one = grid["one"][pj["name"]]
                d = np.array(one["dchi2"], float)
                cen = np.sqrt(ex[:-1] * ex[1:]) if pj["log"] else 0.5 * (ex[:-1] + ex[1:])
                for k, (name, v) in enumerate(lv1):
                    ax.axhline(v, color="#8a8984", lw=0.6, ls=LEVEL_STYLES[k % 3], zorder=1)
                    if i == 0:
                        ax.text(0.98, v / ytop + 0.01, _sigma(name), transform=ax.transAxes, va="bottom",
                                ha="right", fontsize=6.5 if paper else 7, color="#52514e", zorder=2)
                for k in range(bins):
                    if not one["points"][k]:
                        ax.axvspan(ex[k], ex[k + 1], color=EMPTY, lw=0, zorder=0)
                        any_empty = True
                    elif not np.isfinite(d[k]):
                        ax.axvspan(ex[k], ex[k + 1], color=NOCHI2, lw=0, zorder=0)
                        any_nochi2 = True
                ax.plot(cen, np.clip(d, None, ytop * 1.5), drawstyle="steps-mid", color=REGION_EDGE, lw=1.2,
                        zorder=3)
                if best is not None:
                    ax.plot([best[pj["name"]]], [0.0], marker="*", ms=8 if paper else 10, mfc="white", mec=INK,
                            mew=0.9, ls="none", zorder=5, clip_on=False)
                ax.set_ylim(0, ytop)
                if i == 0:
                    ax.set_ylabel(r"$\Delta\chi^2$")
                else:
                    ax.yaxis.tick_right()
                    ax.tick_params(axis="y", labelleft=False, labelright=(i == n - 1))
            else:
                two = grid["two"][f"{i},{j}"]
                ey = _edges(pi, bins)
                D = np.array(two["dchi2"], float)                 # [ix][iy]
                state = np.array(two["state"], int)               # 0 no point, 1 points without chi2, 2 chi2
                band = np.full(D.shape, np.nan)
                for k, (_, v) in enumerate(reversed(lv2)):
                    band = np.where((state == 2) & (D < v), len(lv2) - 1 - k, band)
                band = np.where((state == 2) & np.isnan(band), len(lv2), band)
                bands_seen |= {int(b) for b in band[np.isfinite(band)]}
                ax.pcolormesh(ex, ey, np.ma.masked_invalid(band.T), cmap=cmap, norm=norm, zorder=1,
                              edgecolors="none")
                empty = [Rectangle((ex[a], ey[b]), ex[a + 1] - ex[a], ey[b + 1] - ey[b])
                         for a in range(bins) for b in range(bins) if state[a][b] == 0]
                nochi = [Rectangle((ex[a], ey[b]), ex[a + 1] - ex[a], ey[b + 1] - ey[b])
                         for a in range(bins) for b in range(bins) if state[a][b] == 1]
                if empty:
                    ax.add_collection(PatchCollection(empty, facecolor=EMPTY, edgecolor="none", zorder=0.5))
                    any_empty = True
                if nochi:
                    ax.add_collection(PatchCollection(nochi, facecolor=NOCHI2, edgecolor="none", lw=0, zorder=1.5))
                    any_nochi2 = True
                if best is not None:
                    ax.plot([best[pj["name"]]], [best[pi["name"]]], marker="*", ms=8 if paper else 10, mfc="white",
                            mec=INK, mew=0.9, ls="none", zorder=5)
                ax.set_ylim(ey[0], ey[-1])
                if pi["log"]:
                    ax.set_yscale("log")
                    _log_ticks(ax.yaxis, ey[0], ey[-1])
                if j == 0:
                    ax.set_ylabel(lab(pi["name"]))
                else:
                    ax.tick_params(axis="y", labelleft=False)
            ax.set_xlim(ex[0], ex[-1])
            if pj["log"]:
                ax.set_xscale("log")
                _log_ticks(ax.xaxis, ex[0], ex[-1])
            else:
                ax.xaxis.set_major_locator(MaxNLocator(4, prune="both"))
            if i != j and not pi["log"]:
                ax.yaxis.set_major_locator(MaxNLocator(4, prune="both"))
            if i == n - 1:
                ax.set_xlabel(lab(pj["name"]))
                if n >= 3:
                    ax.tick_params(axis="x", labelrotation=40)
            else:
                ax.tick_params(axis="x", labelbottom=False)
            if not paper:
                for sp in ax.spines.values():
                    sp.set_color(INVALID)
    handles = []
    for k, (name, v) in enumerate(lv2):
        if k in bands_seen:
            handles.append(Patch(facecolor=REGION_FILL[k], edgecolor="none",
                                 label=rf"$\Delta\chi^2 < {v:.2f}$ ({_sigma(name)}, 2D)"))
    if len(lv2) in bands_seen:
        handles.append(Patch(facecolor="white", edgecolor=INVALID, lw=0.6,
                             label=_txt(_sigma(tr("excluded at more than {0}", lv2[-1][0])))))
    handles.append(Line2D([], [], color=REGION_EDGE, lw=1.2,
                          label=_txt(tr("1D profile; lines at Δχ² = 1, 4, 9"))))
    if any_nochi2:
        handles.append(Patch(facecolor=NOCHI2, edgecolor="none",
                             label=_txt(tr("no chi2 (EFT not valid, excluded by HiggsBounds or the Z' searches, or the chain failed)"))))
    if any_empty:
        handles.append(Patch(facecolor=EMPTY, edgecolor="none", label=_txt(tr("no point in the bin"))))
    if best is not None:
        handles.append(Line2D([], [], marker="*", ms=8, mfc="white", mec=INK, mew=0.9, ls="none",
                              label=_txt(tr("best fit")) + rf" ($\chi^2 = {grid['best_chi2']:.3g}$)"))
    if legend != "none":
        corner_ax = axes[0][n - 1]
        corner_ax.legend(handles=handles, loc="upper right", frameon=False, fontsize=6.5 if paper else 8,
                         borderaxespad=0.0)
    fig.subplots_adjust(hspace=0.06, wspace=0.06, top=0.96 if title else 0.98, right=0.97)
    if title:
        fig.suptitle(_txt(title), fontsize=None if paper else 9, color=INK if paper else "#52514e", y=0.995)
    _save(fig, out)
    plt.close(fig)
    report.update({"bands": sorted(bands_seen), "empty_bins": any_empty, "bins_without_chi2": any_nochi2})
    return Path(out)


def file_digest(path):
    """sha256 (first 16 hex digits), size and modification time of a file, to tell later which version of a
    table a figure was drawn from."""
    import hashlib
    import time
    p = Path(path)
    if not p.is_file():
        return {"sha256": None}
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    st = p.stat()
    return {"sha256": h.hexdigest()[:16], "bytes": st.st_size,
            "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime))}
