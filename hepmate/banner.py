"""ASCII banner for ``hepmate --version`` (plain ASCII: safe on any terminal and code page)."""

TAGLINE = "Your AI companion for high energy physics"

_ART = (
    r" |    |",
    r" +~~~~+",
    r" |    |",
)


def banner(version: str) -> str:
    """Two fermion lines joined by a wavy boson (the logo mark), with the name, version and tagline beside it."""
    side = (f"HEPmate {version}", TAGLINE, "")
    return "\n".join(f"{art}   {txt}".rstrip() for art, txt in zip(_ART, side)) + "\n"
