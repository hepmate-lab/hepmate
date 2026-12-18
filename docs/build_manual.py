"""Build the LaTeX/PDF manual from the Markdown pages of docs/.

    python docs/build_manual.py            # docs/manual/hepmate-manual.tex and .pdf
    python docs/build_manual.py --no-pdf   # only the .tex

Needs pandoc (2.9.2 or later), xelatex and bibtex (latexmk is used if present). The pages are the single source: the same files
are the web/Markdown documentation and the chapters of the manual, and the command reference is regenerated from
``--help`` first. For the PDF only, the links between pages become links inside the manual, and the filter
``manual/manual.lua`` sets the names of the programs, the citations (``manual/manual.bib``, generated from
``hepmate/data/references.json`` and ``manual/physics.bib``) and the mathematics.
"""
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parent
OUT = DOCS / "manual"
# The chapters, in parts. Every page of docs/ is a chapter (a test checks it).
PARTS = [
    ("Getting started", ["index.md", "usage.md", "features.md", "install.md", "windows.md", "macos.md",
                         "workspace.md", "assistant.md"]),
    ("Describing and checking a model", ["model-format.md", "check.md"]),
    ("The programs of the chain", ["steps/sarah.md", "steps/spheno.md", "steps/micromegas.md", "steps/higgstools.md",
                                   "steps/zprime.md", "steps/madgraph.md", "steps/matchete.md", "steps/dsixtools.md",
                                   "steps/flavio.md", "steps/smelli.md", "steps/sym2int.md"]),
    ("The whole chain and the parameter space", ["pipeline.md", "scan-fit-plot.md", "calc.md"]),
    ("What to trust", ["validation.md", "known-limitations.md"]),
    ("Reference", ["commands.md", "roadmap.md", "adding_a_step.md", "bundle.md"]),
]
ORDER = [page for _, pages in PARTS for page in pages]
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
ANCHOR = re.compile(r'<a id="([^"]+)"></a>')
FENCE = re.compile(r"^\s*```")


COVER = r"""\begin{titlepage}
\centering
\vspace*{4cm}
\includegraphics[width=0.72\textwidth]{../assets/logo/hepmate-logo-light.pdf}\par
\vspace{1.5cm}
{\sffamily\LARGE\color{hbblue} Your AI companion for high energy physics\par}
\vspace{0.8cm}
{\sffamily\Large User manual\par}
\vspace{2.5cm}
{\sffamily\large Avelino Vicente\par}
\vfill
{\sffamily @VERSION@ \quad @DATE@\par}
\vspace{0.6cm}
{\small\sffamily Used with an AI assistant or by hand; every number comes from the physics programs it drives.\par}
\end{titlepage}
"""


def version():
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "hepmate" / "__init__.py").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def page_id(name):
    return "p-" + name[:-3].replace("/", "-")


def safe(text):
    """An identifier LaTeX and hyperref take as it is."""
    return re.sub(r"[^A-Za-z0-9_-]", lambda m: "u%04x" % ord(m.group()), text)


def slug(heading):
    """The anchor GitHub gives a heading (the links between the pages are written with it)."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower().replace("`", "")).replace(" ", "-")


def chapter(name):
    """A page as a chapter: headings with identifiers unique in the manual, links between pages kept as links."""
    pid, here = page_id(name), (DOCS / name).parent
    lines, out, fenced, counts = (DOCS / name).read_text(encoding="utf-8").splitlines(), [], False, {}
    titled = False

    def link(m):
        text, target = m.group(1), m.group(2)
        if re.match(r"(https?|mailto):", target):
            return m.group(0)
        path, _, anchor = target.partition("#")
        if not path:
            return f"[{text}](#{pid}--{safe(anchor)})"
        if path.endswith(".md"):
            try:
                ref = (here / path).resolve().relative_to(DOCS).as_posix()
            except ValueError:
                return text
            if ref in ORDER:
                return f"[{text}](#{page_id(ref)}--{safe(anchor)})" if anchor else f"[{text}](#{page_id(ref)})"
        return text                       # a file of the repository: plain text in the PDF

    for line in lines:
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            h = HEADING.match(line)
            if h:
                s = slug(h.group(2))
                n = counts.get(s, 0)
                counts[s] = n + 1
                if len(h.group(1)) == 1 and not titled:
                    ident, titled = pid, True
                else:
                    ident = f"{pid}--{safe(s if n == 0 else f'{s}-{n}')}"
                line = f"{h.group(1)} {h.group(2)} {{#{ident}}}"
            else:
                alone = ANCHOR.fullmatch(line.strip()) is not None
                line = ANCHOR.sub(lambda m: f"[]{{#{pid}--{safe(m.group(1))}}}", line)
                if alone:                 # its own paragraph, so that a heading after it stays a heading
                    line += "\n"
        out.append(line)
    # links, also those whose text runs over two lines, outside the code blocks
    parts = re.split(r"(^\s*```.*?^\s*```[^\n]*$)", "\n".join(out), flags=re.M | re.S)
    text = "".join(p if p.lstrip().startswith("```") else LINK.sub(link, p) for p in parts)
    return text.strip() + "\n"


def linked(bib):
    """Every entry with an arXiv number gets a link to it (natbib's styles print no eprint field)."""
    out = []
    for entry in re.split(r"\n(?=@)", bib):
        m = re.search(r"^\s*eprint = \{([^}]+)\}", entry, re.M)
        if m:
            link = r"\href{https://arxiv.org/abs/%s}{arXiv:%s}" % (m.group(1), m.group(1))
            n = re.search(r"^(\s*note = \{)(.*)\},?$", entry, re.M)
            if n:
                entry = entry[:n.start(2)] + n.group(2) + ", " + link + entry[n.end(2):]
            else:
                entry = re.sub(r"\n\}\s*$", lambda _: f",\n  note = {{{link}}}\n}}\n", entry.rstrip() + "\n")
        out.append(entry)
    return "\n".join(out)


BIBLIOGRAPHY = r"""
\clearpage
\phantomsection
\addcontentsline{toc}{part}{References}
\bibliographystyle{unsrtnat}
\bibliography{manual}
"""


def pandoc_version():
    """The version of pandoc as a tuple, or None if it is not installed."""
    if not shutil.which("pandoc"):
        return None
    out = subprocess.run(["pandoc", "--version"], capture_output=True, text=True).stdout
    m = re.search(r"pandoc\S*\s+(\d+(?:\.\d+)*)", out)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def main():
    found = pandoc_version()
    if found is None or found < (2, 9, 2):
        # the filter manual.lua needs the Inlines filters of pandoc 2.9.2
        sys.exit("pandoc 2.9.2 or later is needed (found: %s)" % (".".join(map(str, found)) if found else "none"))
    subprocess.run([sys.executable, str(DOCS / "generate_reference.py")], check=True)
    OUT.mkdir(exist_ok=True)
    src = OUT / "hepmate-manual.md"
    body = []
    for title, pages in PARTS:
        body.append("\\part{" + title + "}\n")
        body += [chapter(n) for n in pages]
    body.append(BIBLIOGRAPHY)
    src.write_text("\n\n".join(body), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    from hepmate.cite import bibtex, load
    bib = bibtex(list(load()["references"])) + "\n" + (OUT / "physics.bib").read_text(encoding="utf-8")
    (OUT / "manual.bib").write_text("% Generated by docs/build_manual.py from hepmate/data/references.json and "
                                    "manual/physics.bib: do not edit\n\n" + linked(bib), encoding="utf-8")
    cover = OUT / "cover.tex"
    cover.write_text(COVER.replace("@DATE@", f"{datetime.date.today():%B %Y}")
                     .replace("@VERSION@", f"Version {version()}" if version() else ""), encoding="utf-8")
    tex = OUT / "hepmate-manual.tex"
    subprocess.run(["pandoc", str(src), "-s", "-o", str(tex), "--from", "markdown+pipe_tables",
                    "--top-level-division=chapter", "--toc", "--toc-depth=2", "--number-sections", "--no-highlight",
                    "-V", "documentclass=book", "-V", "classoption=a4paper,11pt,openany",
                    "-V", "geometry:margin=2.5cm", "-V", "colorlinks=true", "-V", "linkcolor=hbblue",
                    "-V", "urlcolor=hbblue", "-V", "title-meta=HEPmate: user manual", "-V", "author-meta=Avelino Vicente",
                    "-H", str(OUT / "header.tex"), "-B", str(cover), "--lua-filter", str(OUT / "manual.lua")],
                   check=True)
    print("wrote", tex)
    if "--no-pdf" in sys.argv:
        return
    if shutil.which("latexmk"):
        cmd = ["latexmk", "-xelatex", "-interaction=nonstopmode", "-halt-on-error", tex.name]
    else:
        x = f"xelatex -interaction=nonstopmode {tex.name}"
        cmd = ["sh", "-c", f"{x} && bibtex {tex.stem} && {x} && {x}"]
    p = subprocess.run(cmd, cwd=OUT, capture_output=True, text=True)
    if p.returncode != 0:
        print(p.stdout[-3000:], p.stderr[-1000:])
        raise SystemExit("LaTeX failed (see docs/manual/hepmate-manual.log)")
    print("wrote", OUT / "hepmate-manual.pdf")


if __name__ == "__main__":
    main()
