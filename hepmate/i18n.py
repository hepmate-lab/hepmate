"""User-interface language selection and message lookup.

The source text of every message is its English form, which doubles as the lookup key:
``t("Log: {0}", path)``.  Catalogs for the other languages live in ``hepmate/locales/<code>.json``
(``{"English text": "translation"}``); a message missing from a catalog is shown in English.

Language priority: ``--lang`` on the command line, the ``HEPMATE_LANG`` environment variable,
``language:`` in ``workspace.yaml``, English. ``hepmate ui`` puts the language chosen in its interface (kept per work
folder) between ``--lang`` and the rest.
"""
import json
import os
import re
from pathlib import Path

from . import compat

LANGUAGES = {"en": "English", "es": "Español", "de": "Deutsch", "fr": "Français", "it": "Italiano", "ja": "日本語", "zh": "中文"}
DEFAULT = "en"
_ALIASES = {"english": "en", "spanish": "es", "español": "es", "espanol": "es", "castellano": "es",
            "german": "de", "deutsch": "de", "french": "fr", "français": "fr", "francais": "fr",
            "italian": "it", "italiano": "it",
            "japanese": "ja", "日本語": "ja", "nihongo": "ja", "ja-jp": "ja", "ja_jp": "ja",
            "chinese": "zh", "中文": "zh", "zh-cn": "zh", "zh_cn": "zh", "zh-hans": "zh"}
_LOCALES = Path(__file__).with_name("locales")
_state = {"lang": DEFAULT, "cat": {}, "cli": None}


def normalize(code):
    """'es_ES.UTF-8' -> 'es', 'Deutsch' -> 'de'; None if it is not a supported language."""
    if not code:
        return None
    c = str(code).strip().lower()
    c = _ALIASES.get(c, c)
    c = re.split(r"[._@-]", c)[0] if c not in LANGUAGES else c
    return c if c in LANGUAGES else None


def _load(code):
    f = _LOCALES / f"{code}.json"
    if code == DEFAULT or not f.is_file():
        return {}
    return json.loads(f.read_text(encoding="utf-8"))


def set_language(code):
    """Select the language; returns the code actually in use (English if unknown)."""
    code = normalize(code) or DEFAULT
    _state["lang"], _state["cat"] = code, _load(code)
    return code


def get_language():
    return _state["lang"]


def cli_language():
    """The language given with --lang on the command line (None if none was given)."""
    return _state.get("cli")


def workspace_language(root):
    """The ``language:`` key of ``<root>/workspace.yaml`` (None if absent or unreadable)."""
    try:
        import yaml
        d = yaml.safe_load((Path(root) / "workspace.yaml").read_text(encoding="utf-8")) or {}
        return normalize(d.get("language"))
    except Exception:
        return None


def resolve(cli=None, workspace_root=None):
    """Apply the priority --lang > HEPMATE_LANG > workspace.yaml > English; returns the code."""
    _state["cli"] = normalize(cli)
    for cand in (normalize(cli), normalize(compat.env_lang(os.environ)),
                 workspace_language(workspace_root) if workspace_root else None):
        if cand:
            return set_language(cand)
    return set_language(DEFAULT)


_COMMAND = []


def command():
    """How the user starts HEPmate: ``hepmate`` when it is installed, ``python -m hepmate`` from a checkout."""
    if not _COMMAND:
        try:
            from . import resources
            _COMMAND.append("hepmate" if resources.installed() else "python -m hepmate")
        except Exception:
            _COMMAND.append("python -m hepmate")
    return _COMMAND[0]


def t(key, *args):
    """Translate ``key`` (English text with {0}, {1}... placeholders) and fill in ``args``. A message that shows a
    command as ``python -m hepmate ...`` shows the installed command (``hepmate ...``) when HEPmate is installed."""
    msg = _state["cat"].get(key, key)
    msg = msg.format(*args) if args else msg
    if "python -m hepmate" in msg and command() != "python -m hepmate":
        msg = msg.replace("python -m hepmate", command())
    return msg
