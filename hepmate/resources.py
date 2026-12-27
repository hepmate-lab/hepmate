"""Where the files that are not Python code live: the agent instructions, the skills, the docs and the examples.

In a checkout of the repository they are where they always were (``CLAUDE.md``, ``AGENTS.md``,
``.claude/skills/``, ``.claude/agents/``, ``.claude/settings.json``, ``docs/``, ``examples/``), and that copy is the one used, so editing
the repository changes what the assistant reads. An installed HEPmate (``pip``/``uv tool install``) has no
repository: the build puts a copy of the same files in ``hepmate/_shared/`` inside the package (see
``pyproject.toml``), with these names:

    _shared/CLAUDE.md, _shared/AGENTS.md, _shared/skills/<name>/SKILL.md, _shared/agents/<name>.md,
    _shared/claude-settings.json,
    _shared/docs/..., _shared/examples/*.yaml
"""
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent            # .../hepmate (the package)
SHARED = PACKAGE / "_shared"                          # copy made by the build (installed HEPmate)

# name used by the rest of the code -> path in a checkout of the repository
_IN_CHECKOUT = {
    "CLAUDE.md": "CLAUDE.md",
    "AGENTS.md": "AGENTS.md",
    "skills": ".claude/skills",
    "agents": ".claude/agents",
    "claude-settings.json": ".claude/settings.json",
    "docs": "docs",
    "examples": "examples",
}


def checkout():
    """The repository folder that contains the package, or None for an installed HEPmate."""
    root = PACKAGE.parent
    if (root / "CLAUDE.md").is_file() and (root / ".claude" / "skills").is_dir() and (root / "tests").is_dir():
        return root
    return None


def path(name):
    """Path of a shared file or folder (``CLAUDE.md``, ``skills``, ``docs``, ...): the repository copy when HEPmate
    runs from a checkout, the packaged copy otherwise. The path may not exist (an incomplete installation)."""
    if name not in _IN_CHECKOUT:
        raise KeyError(name)
    root = checkout()
    if root is not None:
        return root / _IN_CHECKOUT[name]
    return SHARED / name


def installed():
    """True when HEPmate runs from an installed package (no repository around it)."""
    return checkout() is None
