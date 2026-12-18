"""LaTeX report (English): summary, charge table, explicit Lagrangian and all the checks.

Compiles with pdflatex (standard TeX Live packages only).
"""
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from .checks import canon, fmt

GREEK = {"alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda",
         "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega"}
GREEK_UP = {"Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega"}

PREAMBLE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{mathpazo}
\linespread{1.06}
\usepackage{microtype}
\usepackage[a4paper,margin=2.4cm,headheight=15pt]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{array,booktabs,longtable}
\usepackage[table]{xcolor}
\usepackage{pifont}
\usepackage{enumitem}
\usepackage{needspace}
\usepackage{titlesec}
\usepackage{fancyhdr}
\usepackage[most]{tcolorbox}
\usepackage[colorlinks=true,linkcolor=accent,urlcolor=accent,pdfborder={0 0 0}]{hyperref}

\definecolor{accent}{HTML}{1F4E79}
\definecolor{accentlight}{HTML}{EAF0F7}
\definecolor{rowgray}{HTML}{F6F8FA}
\definecolor{okgreen}{HTML}{2E7D32}
\definecolor{badred}{HTML}{C62828}
\definecolor{warnamber}{HTML}{D98200}
\definecolor{muted}{HTML}{5F6B7A}

\newcommand{\ok}{\textcolor{okgreen}{\ding{51}}}
\newcommand{\bad}{\textcolor{badred}{\ding{55}}}
\newcommand{\warn}{\textcolor{warnamber}{$\blacktriangle$}}
\newcommand{\hc}{\text{h.c.}}

\titleformat{\section}{\Large\bfseries\color{accent}}{\thesection}{0.7em}{}[\vspace{-0.6ex}{\color{accent!35}\titlerule[0.6pt]}]
\newcommand{\sect}[1]{\Needspace{10\baselineskip}\section{#1}}
\titlespacing*{\section}{0pt}{3.0ex plus 1ex minus .2ex}{1.6ex}
\setlist[itemize]{leftmargin=1.4em,itemsep=0.35ex,topsep=0.6ex,label={\color{accent}\textbullet}}
\setlist[itemize,2]{label={\color{muted}\textendash}}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0.7ex}
\renewcommand{\arraystretch}{1.25}
\setlength{\extrarowheight}{4pt}

\pagestyle{fancy}
\fancyhf{}
\fancyhead[L]{\small\color{muted}\textsc{%(name)s}}
\fancyhead[R]{\small\color{muted}Model analysis}
\fancyfoot[C]{\small\color{muted}\thepage}
\renewcommand{\headrulewidth}{0.4pt}
\renewcommand{\headrule}{{\color{accent!30}\hrule width\headwidth height\headrulewidth}}
"""


def tex_escape(s):
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
           "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\^{}"}
    return "".join(rep.get(c, c) for c in str(s))


def _greek(base):
    if base in GREEK or base in GREEK_UP:
        return "\\" + base
    if base[:1].upper() + base[1:] in GREEK_UP:
        return "\\" + base
    if base.lower() in GREEK:                       # e.g. 'Chi' -> \chi (no capital chi in LaTeX)
        return "\\" + base.lower()
    return None


def field_tex(f):
    if f.latex:
        return f.latex
    n = f.name
    m = re.fullmatch(r"([a-z])c", n)                # uc -> u^c
    if m:
        return f"{m.group(1)}^c"
    g = _greek(n)
    if g:
        return g
    m = re.fullmatch(r"([A-Za-z]+?)([A-Z0-9]+)", n)
    if m and _greek(m.group(1)):
        return f"{_greek(m.group(1))}_{{{m.group(2)}}}"
    m = re.fullmatch(r"([A-Za-z])([A-Za-z0-9]+)", n)
    if m and n not in ("Q",) and len(n) <= 3:
        return f"{m.group(1)}_{{{m.group(2)}}}"
    return n


PREFIX = [("lambda", "\\lambda"), ("Lambda", "\\Lambda"), ("lam", "\\lambda"), ("Lam", "\\lambda"),
          ("kappa", "\\kappa"), ("mu", "\\mu"), ("sigma", "\\sigma"), ("theta", "\\theta"),
          ("y", "y"), ("Y", "Y"), ("g", "g"), ("M", "M"), ("m", "m"), ("f", "f"), ("h", "h")]


def _sub(rest):
    rest = rest.lstrip("_")
    g = _greek(rest)
    return g if g else rest


def coupling_tex(model, c):
    opt = (model.sarah.get("couplings", {}) or {}).get(c, {}) or {}
    if opt.get("latex"):
        return opt["latex"]
    m = re.fullmatch(r"(m|mu)_?([A-Za-z]+)2", c)                    # mass parameters m_X^2
    if m:
        return ("m" if m.group(1) == "m" else "\\mu") + f"_{{{_sub(m.group(2))}}}^2"
    for pre, tex in PREFIX:
        if c.startswith(pre) and c != pre:
            return tex + f"_{{{_sub(c[len(pre):])}}}"
        if c == pre:
            return tex
    return r"\mathrm{" + tex_escape(c) + "}"


def group_tex(name):
    """'SU3c' -> SU(3)_c, 'U1Y' -> U(1)_Y, 'Z2' -> Z_2 (math mode, without $)."""
    m = re.fullmatch(r"SU(\d)(\w*)", name)
    if m:
        sub = m.group(2).lstrip("_")
        return f"SU({m.group(1)})" + (f"_{{{sub}}}" if sub else "")
    m = re.fullmatch(r"U1(\w*)", name)
    if m:
        sub = m.group(1).lstrip("_")
        return "U(1)" + (f"_{{{sub}}}" if sub else "")
    m = re.fullmatch(r"Z_?(\d+)(\w*)", name)
    if m:
        return rf"\mathbb{{Z}}_{{{m.group(1)}}}" + (f"^{{{m.group(2)}}}" if m.group(2) else "")
    return r"\mathrm{" + tex_escape(name) + "}"


def anomaly_tex(name):
    m = re.fullmatch(r"Witten\((\w+)\)", name)
    if m:
        return rf"\text{{Witten}}\ {group_tex(m.group(1))}"
    counts = []
    for piece in name.split("·"):
        g, _, k = piece.partition("^")
        k = int(k) if k else 1
        if counts and counts[-1][0] == g:
            counts[-1][1] += k
        else:
            counts.append([g, k])
    out = []
    for g, k in counts:
        t = r"\text{grav}" if g == "grav" else group_tex(g)
        out.append(t + (f"^{{{k}}}" if k > 1 else ""))
    return r"\,".join(out)


def rep_tex(r):
    r = str(r)
    if r.endswith("b"):
        return rf"\overline{{\mathbf{{{r[:-1]}}}}}"
    return rf"\mathbf{{{r}}}"


def _q(x):
    x = Fraction(x)
    if x.denominator == 1:
        return str(x.numerator)
    return ("-" if x < 0 else "") + f"\\tfrac{{{abs(x.numerator)}}}{{{x.denominator}}}"


def _fld(model, n, cj):
    t = field_tex(model.fields[n])
    if cj and not model.fields[n].real:
        return f"{t}^{{\\dagger}}" if not model.fields[n].is_fermion else f"\\overline{{{t}}}"
    return t


def _dirac_body(model, fl):
    """LaTeX of a two-fermion term in Dirac notation, or None."""
    from .report import dirac_order, rh_partner
    dv = dirac_order(model, fl)
    if not dv:
        return None
    bar, is_rh, other, scal = dv
    lab = (rh_partner(model, bar)[1] or field_tex(model.fields[bar])) if is_rh \
        else field_tex(model.fields[bar]) + "^c"
    if isinstance(other, tuple):                 # (B_R)^c
        rp = rh_partner(model, other[0])
        oth = (rp[1] or field_tex(model.fields[other[0]])) + "^c"
    else:
        oth = field_tex(model.fields[other])
    return r"\,".join([rf"\overline{{{lab}}}"] + [_fld(model, n, c) for n, c in scal] + [oth])


def content_tex(model, content):
    from .report import oriented
    c = oriented(model, content)
    return _dirac_body(model, c) or r"\,".join(_fld(model, n, j) for n, j in c)


def term_tex(model, t):
    """(sign, LaTeX of the term without sign, has distinct h.c.)."""
    fl = t["fields"]
    scalars = all(not model.fields[n].is_fermion for n, _ in fl)
    if scalars and len(fl) == 4:
        body = f"({_fld(model, *fl[0])} {_fld(model, *fl[1])})({_fld(model, *fl[2])} {_fld(model, *fl[3])})"
    elif scalars and len(fl) == 2:
        body = f"{_fld(model, *fl[0])} {_fld(model, *fl[1])}"
    else:
        body = _dirac_body(model, fl) or " ".join(_fld(model, n, c) for n, c in fl)
    fac = Fraction(t["factor"].strip() or "1")
    sign = "-" if fac < 0 else "+"
    mag = abs(fac)
    pre = "" if mag == 1 else (f"\\tfrac{{{mag.numerator}}}{{{mag.denominator}}}" if mag.denominator != 1
                               else str(mag.numerator))
    hc = canon(model, list(fl))[1]
    return sign, f"{pre}\\,{coupling_tex(model, t['coupling'])}\\, {body}" + (r" + \hc" if hc else ""), hc


# ----------------------------------------------------------------------------- inline markup
_UNI = [  # raw text -> LaTeX (applied to plain text segments, before escaping)
    (r"\(−1\)\^([LB])", lambda m: rf"$(-1)^{m.group(1)}$"),
    (r"α([₁₂₃])", lambda m: rf"$\alpha_{'₁₂₃'.index(m.group(1)) + 1}$"),
    (r"V₄", lambda m: r"$V_4$"), (r"T₃", lambda m: r"$T_3$"),
    (r"Δ([BL])", lambda m: rf"$\Delta {m.group(1)}$"),
    (r"8π", lambda m: r"$8\pi$"), (r"ρ", lambda m: r"$\rho$"), (r"⇒", lambda m: r"$\Rightarrow$"),
    (r"≤", lambda m: r"$\le$"), (r"→", lambda m: r"$\to$"), (r"−", lambda m: "-"),
    (r"—", lambda m: "---"), (r"–", lambda m: "--"),
    (r"✓", lambda m: r"\ok{}"), (r"✗", lambda m: r"\bad{}"), (r"⚠", lambda m: r"\warn{}"),
    (r"\bZ_(\d+)", lambda m: rf"$\mathbb{{Z}}_{{{m.group(1)}}}$"),
    (r"\bN_DW\b", lambda m: r"$N_{\mathrm{DW}}$"), (r"\bb_Y\b", lambda m: r"$b_Y$"),
    (r"\bE/N\b", lambda m: r"$E/N$"), (r"\b([NE]) = ", lambda m: rf"${m.group(1)}$ = "),
    (r"\b(\d+(?:\.\d+)?)e([+-]\d+)", lambda m: rf"${m.group(1)}\times 10^{{{int(m.group(2))}}}$"),
    (r"10\^(\d+)", lambda m: rf"$10^{{{m.group(1)}}}$"),
]
_UNI_RE = re.compile("|".join(f"(?:{p})" for p, _ in _UNI))


def _plain(text):
    out, pos = [], 0
    for m in _UNI_RE.finditer(text):
        out.append(tex_escape(text[pos:m.start()]))
        for pat, fn in _UNI:
            mm = re.fullmatch(pat, m.group(0))
            if mm:
                out.append(fn(mm))
                break
        pos = m.end()
    out.append(tex_escape(text[pos:]))
    return "".join(out)


def _code_tex(model, s):
    """Backticked text: field contents and coupling names become mathematics."""
    couplings = {t["coupling"] for t in model.declared}
    toks, parts = s.split(), []
    from .report import rh_partner
    rh = {}
    for fn in model.fields:
        rp = rh_partner(model, fn)
        if rp:
            rh[rp[0]] = rp[1] or field_tex(model.fields[fn])
    def _one(nm):
        if nm in rh:
            return rh[nm]
        if nm in model.fields:
            return field_tex(model.fields[nm])
        return None
    for tok in toks:
        m = re.fullmatch(r"bar\((\w+?)(\^c)?\)", tok)
        if m and _one(m.group(1)):
            parts.append(rf"\overline{{{_one(m.group(1))}{'^c' if m.group(2) else ''}}}")
            continue
        m = re.fullmatch(r"(\w+)\^c", tok)
        if m and _one(m.group(1)):
            parts.append(_one(m.group(1)) + "^c")
            continue
        name, star = (tok[:-1], True) if tok.endswith("*") else (tok, False)
        if name in model.fields:
            parts.append(_fld(model, name, star))
        elif name in couplings:
            parts.append(coupling_tex(model, name) + ("^{*}" if star else ""))
        elif re.fullmatch(r"SU\d+\w*|U1\w*", name):
            parts.append(group_tex(name))
        else:
            return r"\texttt{" + tex_escape(s) + "}"
    return "$" + r"\,".join(parts) + "$"


def inline(model, line):
    out = []
    for part in re.split(r"(`[^`]*`|\*\*[^*]*\*\*)", line):
        if part.startswith("`") and part.endswith("`") and len(part) > 1:
            out.append(_code_tex(model, part[1:-1]))
        elif part.startswith("**") and part.endswith("**") and len(part) > 3:
            out.append(r"\textbf{" + inline(model, part[2:-2]) + "}")
        else:
            out.append(_plain(part))
    return "".join(out)


# ----------------------------------------------------------------------------- document
def _title(model):
    return [r"\thispagestyle{empty}",
            r"\vspace*{-1.2cm}",
            r"{\color{accent}\rule{\linewidth}{1.6pt}}\par\vspace{1.2ex}",
            r"{\fontsize{30}{34}\selectfont\bfseries\color{accent} " + tex_escape(model.name) + r"}\par\vspace{0.8ex}",
            r"{\Large Model analysis report}\par\vspace{0.6ex}",
            r"{\small\color{muted} Generated by \texttt{hepmate} on \today}\par",
            r"{\color{accent}\rule{\linewidth}{0.6pt}}\par\vspace{2ex}"]


def _summary(model, res, ex):
    from .report import summary_rows
    sym = {"✓": r"\ok", "✗": r"\bad", "⚠": r"\warn", "": ""}
    L = [r"\begin{tcolorbox}[enhanced,colback=accentlight,colframe=accent,boxrule=0.6pt,arc=2pt,"
         r"left=8pt,right=8pt,top=6pt,bottom=6pt,title={\bfseries Summary},fonttitle=\large,"
         r"coltitle=white,colbacktitle=accent]",
         r"\begin{tabular}{@{}p{0.29\linewidth}@{\hspace{0.6em}}c@{\hspace{0.8em}}p{0.58\linewidth}@{}}"]
    for lab, st, txt in summary_rows(model, res, ex):
        L.append(rf"\textbf{{{tex_escape(lab)}}} & {sym.get(st, '')} & {inline(model, txt)} \\")
    L += [r"\end{tabular}", r"\end{tcolorbox}", ""]
    return L


def _box(title, color, body):
    return ([rf"\begin{{tcolorbox}}[enhanced,colback={color}!6,colframe={color},boxrule=0.5pt,arc=2pt,"
             rf"left=6pt,right=6pt,top=4pt,bottom=4pt,title={{\bfseries {title}}},coltitle=white,"
             rf"colbacktitle={color},fonttitle=\normalsize]"] + body + [r"\end{tcolorbox}"])


def comp_tex(f, q):
    r"""Component of field f with electric charge q, e.g. {\eta}^{+}."""
    from .report import q_tag
    return "{" + field_tex(f) + "}^{" + q_tag(q) + "}"


def components_tex(model):
    """align* rows with every SU(2)_L multiplet written out in components (None if there are none)."""
    from .report import su2_multiplet, component_names
    rows = []
    for f in model.fields.values():
        mp = su2_multiplet(model, f)
        if mp is None:
            continue
        names = component_names(model, f, mp)
        cs = list(names) if names else [comp_tex(f, q) for _, q in mp]
        if len(cs) > 6:
            cs = cs[:2] + [r"\vdots"] + cs[-1:]
        rows.append(rf"{field_tex(f)} &= \begin{{pmatrix}} " + r" \\ ".join(cs) + r" \end{pmatrix}")
    return rows


def _field_table(model, with_q, color=True):
    from .report import _components
    groups = [n for n, _ in model.su] + model.u1
    gl = [g for g, _, _ in model.globals]
    q = with_q and bool(model.electric)
    cols = "l" + "cc" + "c" * len(groups) + ("c" * len(gl)) + ("c" if q else "")
    head = ["Field", "Spin", "Gen."] + [f"${group_tex(g)}$" for g in groups] + [f"${group_tex(g)}$" for g in gl] \
        + (["$Q$"] if q else [])
    bold = (lambda h: r"\textbf{" + h + "}" if not h.startswith("$") else h)
    L = [r"\begin{center}"] + ([r"\rowcolors{2}{rowgray}{white}"] if color else []) \
        + [r"\begin{tabular}{" + cols + "}", r"\toprule",
           (r"\rowcolor{white}" if color else "") + " & ".join(bold(h) for h in head) + r" \\", r"\midrule"]
    for f in model.fields.values():
        row = [f"${field_tex(f)}$" + (r" {\footnotesize (real)}" if f.real else ""),
               r"$\tfrac12$" if f.is_fermion else "$0$", str(f.gen)]
        row += [f"${rep_tex(f.reps[n])}$" for n, _ in model.su]
        row += [f"${_q(f.charges[u])}$" for u in model.u1]
        row += [f"${f.glob[g]}$" for g in gl]
        if q:
            comp = _components(model, f)
            row.append("$" + ",\\ ".join(_q(x) for x in comp.split(", ")) + "$" if comp else "")
        L.append(" & ".join(row) + r" \\")
    return L + [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]


PAPER_PREAMBLE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{amsmath,amssymb}
\usepackage{booktabs,array}
\usepackage{breqn}
\usepackage[a4paper,margin=2.5cm]{geometry}
\newcommand{\hc}{\text{h.c.}}
\renewcommand{\arraystretch}{1.3}
\setlength{\extrarowheight}{5pt}
\begin{document}
"""


def render_paper_tex(model, res):
    """Compact report to paste into a paper: field table (no electric-charge column), SU(2)_L
    components of the multiplets and the Lagrangian split into Yukawa (+ fermion mass) terms and
    scalar potential."""
    L = [PAPER_PREAMBLE]
    L += [r"\section*{" + tex_escape(model.name) + r"}", ""]
    L += [r"\subsection*{Particle content}",
          r"Fermions are given as left-handed Weyl spinors (right-handed fields appear conjugated).", ""]
    L += _field_table(model, with_q=False, color=False)
    comp = components_tex(model)
    if comp:
        L += [r"\subsection*{Components of the $SU(2)_L$ multiplets}",
              r"Colour and generation indices are implicit; the superscript is the electric charge.",
              r"\begin{align*}", r" \\[1.2ex] ".join(comp), r"\end{align*}", ""]
    yuk, pot = [], []
    for t in model.declared:
        (yuk if any(model.fields[n].is_fermion for n, _ in t["fields"]) else pot).append(t)

    def body(t):
        sign, tx, hc = term_tex(model, t)
        tx = tx[:-len(r" + \hc")] if tx.endswith(r" + \hc") else tx
        tx = tx[2:] if tx.startswith(r"\,") else tx
        return sign, tx, hc

    def expr(terms, single_hc):
        """Terms on one line (the line breaks are left to breqn). With ``single_hc`` the terms that
        have a distinct h.c. come first and share a single '+ h.c.'; otherwise every term with a
        distinct h.c. is written as (term + h.c.)."""
        items = [body(t) for t in terms]
        if single_hc:
            items = [x for x in items if x[2]] + [x for x in items if not x[2]]
        n_hc = sum(1 for x in items if x[2]) if single_hc else 0
        txt = ""
        for i, (sign, tx, hc) in enumerate(items):
            if not single_hc and hc:
                tx = (r"\left(" + tx + r" + \hc\right)") if "(" in tx else f"({tx} + " + r"\hc)"
            txt += (("" if sign == "+" else "- ") if i == 0 else f" {sign} ") + tx
            if single_hc and n_hc and i == n_hc - 1:
                txt += r" + \hc"
        return txt
    L += [r"\subsection*{Lagrangian}",
          r"Besides the kinetic and gauge terms, the Lagrangian contains the Yukawa interactions and fermion "
          r"mass terms" + ("" if yuk else " (none)") + r" and the scalar potential $\mathcal{V}$:", ""]
    if yuk:
        L += [r"\begin{dmath*}", r"-\mathcal{L}_Y = " + expr(yuk, True) + r",", r"\end{dmath*}"]
    if pot:
        L += [r"\begin{dmath*}", r"\mathcal{V} = " + expr(pot, False)
              + ".", r"\end{dmath*}"]
    L += [r"{\small Gauge indices are contracted into the singlet (with $\epsilon$ where needed) and, in "
          r"scalar terms, pairwise.}", "", r"\end{document}"]
    return "\n".join(L)


def write_paper_tex(model, res, path, pdf=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_paper_tex(model, res), encoding="utf-8")
    out = {"tex": str(path), "pdf": None, "log": None}
    if pdf:
        exe = shutil.which("pdflatex")
        if not exe:
            out["log"] = "pdflatex not found"
            return out
        p = subprocess.run([exe, "-interaction=nonstopmode", "-halt-on-error", path.name],
                           cwd=path.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
        pdfp = path.with_suffix(".pdf")
        out["pdf"] = str(pdfp) if p.returncode == 0 and pdfp.exists() else None
        out["log"] = None if out["pdf"] else p.stdout[-2000:]
    return out


def render_tex(model, res, ex=None):
    from .report import _components, _code
    groups = [n for n, _ in model.su] + model.u1
    gl = [g for g, _, _ in model.globals]
    L = [PREAMBLE % {"name": tex_escape(model.name)}, r"\begin{document}"] + _title(model)
    L += _summary(model, res, ex)

    # --- particle content
    L += [r"\sect{Particle content}",
          r"Fermions are left-handed Weyl spinors (right-handed fields appear conjugated); $Q = "
          + (" + ".join(f"T_3^{{{group_tex(g)}}}" for g in model.electric["T3_of"])
             if isinstance(model.electric.get("T3_of"), (list, tuple)) else "T_3") + " + Y$.", ""]
    cols = "l" + "cc" + "c" * len(groups) + ("c" * len(gl)) + ("c" if model.electric else "")
    head = ["Field", "Spin", "Gen."] + [f"${group_tex(g)}$" for g in groups] + [f"${group_tex(g)}$" for g in gl] \
        + (["$Q$"] if model.electric else [])
    L += [r"\begin{center}", r"\rowcolors{2}{rowgray}{white}", r"\begin{tabular}{" + cols + "}", r"\toprule",
          r"\rowcolor{white}" + " & ".join(r"\textbf{" + h + "}" if not h.startswith("$") else h for h in head)
          + r" \\", r"\midrule"]
    for f in model.fields.values():
        row = [f"${field_tex(f)}$" + (r" {\footnotesize\color{muted}(real)}" if f.real else ""),
               r"$\tfrac12$" if f.is_fermion else "$0$", str(f.gen)]
        row += [f"${rep_tex(f.reps[n])}$" for n, _ in model.su]
        row += [f"${_q(f.charges[u])}$" for u in model.u1]
        row += [f"${f.glob[g]}$" for g in gl]
        if model.electric:
            comp = _components(model, f)
            row.append("$" + ",\\ ".join(_q(x) for x in comp.split(", ")) + "$" if comp else "")
        L.append(" & ".join(row) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]
    comp = components_tex(model)
    if comp:
        L += [r"\sect{Components of the $SU(2)_L$ multiplets}",
              r"Colour and generation indices are implicit; the superscript is the electric charge.",
              r"\begin{align*}", r" \\[1.2ex] ".join(comp), r"\end{align*}", ""]

    # --- Lagrangian
    L += [r"\sect{Lagrangian}",
          r"Besides the kinetic and gauge terms, the Lagrangian contains", r"\begin{align*}"]
    rows = []
    for i, (t, chk) in enumerate(zip(model.declared, res["declared"]["terms"])):
        sign, tx, _ = term_tex(model, t)
        mark = r" \quad \bad\ \text{\small not allowed}" if not chk["ok"] else ""
        lead = r"-\mathcal{L} \supset {} & " if i == 0 else "& "
        rows.append(lead + ("" if (i == 0 and sign == "+") else sign + " ") + tx + mark)
    L.append(r" \\ ".join(rows) if rows else r"-\mathcal{L} \supset {} & 0")
    L += [r"\end{align*}",
          r"{\small\color{muted} Field products indicate the content; gauge indices are contracted into the "
          r"singlet (with $\epsilon$ where needed) and, in scalar terms, pairwise. Fermions: the Weyl product "
          r"$\psi\chi$ is written $\overline{F_R}\,\psi$ when $\chi=(F_R)^c$, and $\overline{\psi^c}\,\chi$ otherwise.}", ""]

    # --- anomalies
    L += [r"\sect{Gauge anomalies}", r"\begin{center}", r"\rowcolors{2}{rowgray}{white}",
          r"\begin{tabular}{lcc}", r"\toprule", r"\rowcolor{white}\textbf{Anomaly} & \textbf{Value} & \\", r"\midrule"]
    for a in res["anomalies"]:
        L.append(f"${anomaly_tex(a['name'])}$ & ${_q(a['value'])}$ & "
                 + (r"\ok" if a["ok"] else r"\bad\ \textcolor{badred}{does not cancel}") + r" \\")
    L += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]

    # --- declared terms and completeness
    dec = res["declared"]
    L += [r"\sect{Declared terms and completeness}", r"\begin{center}", r"\rowcolors{2}{rowgray}{white}",
          r"\begin{tabular}{llcl}", r"\toprule",
          r"\rowcolor{white}\textbf{Coupling} & \textbf{Operator} & \textbf{Dim.} & \\", r"\midrule"]
    for t, d in zip(dec["terms"], model.declared):
        st = r"\ok" if t["ok"] else r"\bad\ " + tex_escape("; ".join(t["reasons"]))
        if t["ok"] and not t["renorm"]:
            st += r" {\small\color{muted}(non-renormalisable)}"
        if t["flags"]:
            st += r" \warn\ {\small " + tex_escape("; ".join(t["flags"])) + "}"
        L.append(f"${coupling_tex(model, t['coupling'])}$ & ${content_tex(model, d['fields'])}$ & "
                 f"${_q(t['dim'])}$ & {st} \\\\")
    L += [r"\bottomrule", r"\end{tabular}", r"\end{center}", ""]
    if dec["missing"]:
        body = [r"These operators are allowed by the symmetries but do not appear in the Lagrangian:",
                r"\begin{itemize}"]
        for o in dec["missing"]:
            body.append(rf"\item ${content_tex(model, o['content'])}" + (r" + \hc" if o["hc"] else "") + "$"
                        + rf" \quad {{\small\color{{muted}}dim {_q(o['dim'])}, {o['mult']} independent "
                        + ("contractions" if o["mult"] > 1 else "contraction") + "}")
        body.append(r"\end{itemize}")
        L += _box("Missing terms", "warnamber", body) + [""]
    else:
        L += [r"\ok\ No allowed renormalisable term is missing (at the level of field content).", ""]
    for key, n, m in dec["undercount"]:
        L.append(rf"\warn\ ${content_tex(model, key)}$: {n} term(s) declared, but there are {m} independent contractions.\par")
    for key, n, m in dec["overcount"]:
        L.append(rf"\warn\ ${content_tex(model, key)}$: {n} term(s) declared, but only {m} independent contraction(s) exist.\par")

    # --- allowed operators
    L += [rf"\sect{{Allowed operators (dim $\le {res['max_dim']}$)}}",
          r"\rowcolors{2}{rowgray}{white}",
          r"\begin{longtable}{lcc}", r"\toprule",
          r"\rowcolor{white}\textbf{Content} & \textbf{Dim.} & \textbf{Contractions} \\", r"\midrule", r"\endhead",
          r"\bottomrule", r"\endfoot"]
    for o in res["allowed"]:
        L.append(f"${content_tex(model, o['content'])}" + (r" + \hc" if o["hc"] else "") + "$ & "
                 f"${_q(o['dim'])}$ & {o['mult']}" + (r" \warn" if o["flags"] else "") + r" \\")
    L += [r"\end{longtable}", ""]

    # --- accidental symmetries
    s = res["symmetries"]
    ng = s.get("n_gauge_u1", 0)
    L += [r"\sect{Accidental symmetries}",
          rf"The abelian group of field phases of the full allowed Lagrangian has rank \textbf{{{s['free']}}} "
          rf"({ng} gauge $\Rightarrow$ \textbf{{{s['free'] - ng}}} global U(1))"
          + (", with discrete factors " + ", ".join(rf"$\mathbb{{Z}}_{{{d}}}$" for d in s["torsion"])
             if s["torsion"] else ", with no additional discrete factors") + ". A basis of U(1) charges:", ""]
    if s["basis"]:
        fl = s["fields"]
        L += [r"\begin{center}", r"{\small", r"\setlength{\tabcolsep}{4pt}",
              r"\begin{tabular}{" + "c" * len(fl) + "}", r"\toprule",
              " & ".join(f"${field_tex(model.fields[n])}$" for n in fl) + r" \\", r"\midrule"]
        for v in s["basis"]:
            L.append(" & ".join(f"${x}$" for x in v) + r" \\")
        L += [r"\bottomrule", r"\end{tabular}}", r"\end{center}"]
    L += [r"{\small\color{muted} Only operators built from the fields as given are counted (no flavour "
          r"structure); flavour symmetries need a separate analysis.}", ""]

    if ex:
        L += _extras_tex(model, ex)
    L += [r"\end{document}"]
    return "\n".join(L)


def _extras_tex(model, ex):
    """The extra analyses: the markdown text of report.py, converted to LaTeX sections and lists."""
    from .report import render_extras_md
    md = render_extras_md(model, ex).splitlines()
    L, depth = [], 0

    def close(to):
        nonlocal depth
        while depth > to:
            L.append(r"\end{itemize}")
            depth -= 1

    for ln in md:
        if ln.startswith("## "):
            close(0)
            L.append(r"\sect{" + inline(model, ln[3:]) + "}")
        elif ln.startswith("  - "):
            if depth < 2:
                close(1) if depth > 1 else None
                if depth == 0:
                    L.append(r"\begin{itemize}"); depth = 1
                L.append(r"\begin{itemize}"); depth = 2
            L.append(r"\item " + inline(model, ln[4:]))
        elif ln.startswith("- "):
            close(1)
            if depth == 0:
                L.append(r"\begin{itemize}"); depth = 1
            L.append(r"\item " + inline(model, ln[2:]))
        elif ln.strip():
            close(0)
            L.append(inline(model, ln) + r"\par")
    close(0)
    return L


def write_tex(model, res, ex, path, pdf=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_tex(model, res, ex), encoding="utf-8")
    out = {"tex": str(path), "pdf": None, "log": None}
    if pdf:
        exe = shutil.which("pdflatex")
        if not exe:
            out["log"] = "pdflatex not found"
            return out
        for _ in range(2):
            p = subprocess.run([exe, "-interaction=nonstopmode", "-halt-on-error", path.name],
                               cwd=path.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
        pdfp = path.with_suffix(".pdf")
        out["pdf"] = str(pdfp) if p.returncode == 0 and pdfp.exists() else None
        out["log"] = None if out["pdf"] else p.stdout[-2000:]
    return out
