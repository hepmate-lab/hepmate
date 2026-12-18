"""Logo pieces for the web UI (``hepmate ui``): favicon, sidebar header, light/dark switch and launcher icon.

The image files live in ``hepmate/data/logo/`` (runtime) and ``docs/assets/logo/`` (documentation). If one is
missing (an installation without the data files, a tree rebuilt from a text bundle), the interface still starts:
the header shows the name without the mark and Gradio keeps its own favicon.
"""
from html import escape
from pathlib import Path

from .. import resources
from ..banner import TAGLINE

_LOGO_DIR = Path(__file__).resolve().parent.parent / "data" / "logo"
_DOCS_LOGO_DIR = resources.path("docs") / "assets" / "logo"
MARK_PX = 44                     # height of the mark in the sidebar header

THEME_KEY = "hepmate-theme"      # localStorage key of the light/dark choice (per browser)
# Run once when the page has loaded: apply the theme chosen with the switch, unless the address asks for one
# (?__theme=dark), which Gradio has already applied.
THEME_ON_LOAD_JS = """
() => {
  try {
    if (new URL(window.location.href).searchParams.get('__theme')) return;
    const t = localStorage.getItem('%s');
    if (t === 'dark') document.body.classList.add('dark');
    if (t === 'light') document.body.classList.remove('dark');
  } catch (e) {}
}
""" % THEME_KEY
# The switch: Gradio's dark theme is the class ``dark`` on <body>.
THEME_TOGGLE_JS = """
() => {
  const dark = document.body.classList.toggle('dark');
  try { localStorage.setItem('%s', dark ? 'dark' : 'light'); } catch (e) {}
}
""" % THEME_KEY


def favicon_path():
    """Path of the favicon for ``launch(favicon_path=...)``, or None if the file is missing."""
    for name in ("favicon.svg", "favicon-32.png"):
        p = _LOGO_DIR / name
        if p.is_file():
            return str(p)
    return None


def icon_path(kinds=(".png", ".svg")):
    """A square image for the desktop launcher (the 512 px app icon if the docs are there), or None.
    ``kinds``: the file types the launcher accepts (Windows needs ``.ico``)."""
    for p in (_DOCS_LOGO_DIR / "hepmate-icon-512.png", _LOGO_DIR / "favicon.ico", _LOGO_DIR / "favicon-32.png",
              _LOGO_DIR / "favicon.svg"):
        if p.suffix not in kinds:
            continue
        if p.is_file():
            return p
    return None


def sidebar_header_html():
    """Logo mark (single ink, follows the Gradio theme through ``currentColor``), name and tagline, for ``gr.HTML``.
    Without the mark file, only the name and tagline."""
    try:
        mark = (_LOGO_DIR / "hepmate-mark.svg").read_text(encoding="utf-8")
        mark = mark.replace("<svg ", '<svg style="height:100%;width:auto;display:block" ', 1)
        mark = f'<span style="display:inline-flex;height:{MARK_PX}px">{mark}</span>'
    except OSError:
        mark = ""
    return (
        '<div style="display:flex;align-items:center;gap:12px;color:var(--body-text-color)">'
        f'{mark}'
        '<div><div style="font-weight:700;font-size:1.6rem;line-height:1.1">HEPmate</div>'
        f'<div style="font-size:0.85rem;opacity:0.7">{escape(TAGLINE)}</div></div></div>'
    )
