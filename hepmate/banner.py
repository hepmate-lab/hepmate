"""ASCII banner for ``hepmate --version`` (plain ASCII: safe on any terminal and code page)."""

TAGLINE = "Your AI companion for high energy physics"

_ART = (
    r" |    |",
    r" +~~~~+",
    r" |    |",
)


def install_source(pkg_dir=None) -> str:
    """Where the running HEPmate comes from, in a few words that need no translation.

    A git checkout (running from the sources, or installed from them in editable mode): ``git <commit>, <folder>``,
    with ``modified`` when the checkout has changes. An installed package: the address it was installed from (a
    release archive, a git address or a local folder), from uv's receipt (``uv tool install``, the installer) or
    from the package's ``direct_url.json`` (PEP 610, pip); ``PyPI`` when it came from an index. Empty when none
    of this can be told.
    """
    import json
    import subprocess
    from pathlib import Path
    here = Path(pkg_dir) if pkg_dir else Path(__file__).resolve().parent
    try:
        top = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=5)
        if top.returncode == 0 and (Path(top.stdout.strip()) / "hepmate" / "__init__.py").resolve() == \
                (here / "__init__.py").resolve():
            root = str(Path(top.stdout.strip()))          # git writes D:/a/b on Windows
            sha = subprocess.run(["git", "-C", root, "rev-parse", "--short", "HEAD"], capture_output=True,
                                 text=True, timeout=5).stdout.strip()
            dirty = subprocess.run(["git", "-C", root, "status", "--porcelain", "--untracked-files=no"],
                                   capture_output=True, text=True, timeout=5).stdout.strip()
            return f"git {sha}{', modified' if dirty else ''}, {root}"
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        from .installer import receipt_spec
        spec = receipt_spec()[0]                      # `uv tool install` (the installer): uv's receipt
    except Exception:                                   # noqa: BLE001 - a broken receipt: try the package metadata
        spec = None
    if spec:
        return _short(spec.split(" @ ", 1)[1])
    try:
        from importlib.metadata import distribution
        dist = distribution("hepmate")
    except Exception:                                   # noqa: BLE001 - not installed (sources on PYTHONPATH)
        return str(here.parent)
    raw = dist.read_text("direct_url.json")             # pip: PEP 610
    if not raw:
        return "PyPI"
    try:
        info = json.loads(raw)
    except ValueError:
        return ""
    vcs = info.get("vcs_info") or {}
    rev = f" @ {vcs.get('requested_revision') or vcs.get('commit_id', '')[:7]}" if vcs else ""
    return _short(info.get("url", "")) + rev


def _short(url):
    """An install address as a person reads it: a GitHub release or branch as ``github.com/OWNER/REPO REF``, a
    local folder as its path, other addresses without their scheme."""
    import re
    from urllib.parse import unquote, urlparse
    m = re.match(r"https?://github\.com/([^/]+/[^/]+)/archive/(?:refs/(?:tags|heads)/)?(.+?)\.(?:tar\.gz|zip)$", url)
    if m:
        return f"github.com/{m.group(1)} {m.group(2)}"
    if url.startswith("file://"):
        return unquote(urlparse(url).path)
    return re.sub(r"^(git\+)?[a-z]+://", "", url)


def banner(version: str, source: str = "") -> str:
    """Two fermion lines joined by a wavy boson (the logo mark), with the name, version and tagline beside it, and
    where this HEPmate comes from under them (``install_source``)."""
    side = (f"HEPmate {version}", TAGLINE, f"({source})" if source else "")
    return "\n".join(f"{art}   {txt}".rstrip() for art, txt in zip(_ART, side)) + "\n"
