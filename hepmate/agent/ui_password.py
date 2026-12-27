"""The optional password of the web app (``hepmate ui --set-password``), for an app opened from other devices.

The app listens on 127.0.0.1 only, so whoever reaches it is on this computer or comes through a private network that
the user set up (``docs/assistant.md``, "From your phone"). The password is a second lock. Only a salted scrypt hash is
stored, in ``ui-password.json`` in the configuration folder of HEPmate (mode 600); it serves every work folder.
"""
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys

from ..i18n import t
from . import config as cfg

FILE = "ui-password.json"
MIN_LENGTH = 8
PARAMS = {"n": 2 ** 14, "r": 8, "p": 1}


class PasswordFileError(Exception):
    pass


def path():
    return cfg.config_dir() / FILE


def _hash(password, salt, params):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, **params)


def store(password):
    """Write the hash of ``password``; the file is never readable by other users, not even for a moment."""
    salt = secrets.token_bytes(16)
    data = {"scrypt": PARAMS, "salt": salt.hex(), "hash": _hash(password, salt, PARAMS).hex()}
    f = path()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, f)
    return f


def remove():
    """Forget the password; whether there was one."""
    try:
        path().unlink()
        return True
    except FileNotFoundError:
        return False


def checker():
    """``check(user, password)`` for Gradio's ``auth``, or None if no password was chosen. Raises PasswordFileError
    for a file that cannot be used: the app must not start without the password its user expects."""
    f = path()
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        salt, expected = bytes.fromhex(d["salt"]), bytes.fromhex(d["hash"])
        params = {k: int(d["scrypt"][k]) for k in PARAMS}
        _hash("", salt, params)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise PasswordFileError(t("The password of the app cannot be read ({0}: {1}); choose it again with: hepmate "
                                  "ui --set-password", f, e))

    def check(user, password):
        return hmac.compare_digest(_hash(password or "", salt, params), expected)

    return check


def set_from_terminal():
    """``hepmate ui --set-password``: ask for it twice. Never taken from the command line, where it would stay in the
    history of the shell."""
    if not sys.stdin.isatty():
        print("✗ " + t("The password must be typed in a terminal."), file=sys.stderr)
        return 2
    try:
        first = getpass.getpass(t("New password for the app (at least {0} characters): ", MIN_LENGTH))
        if len(first) < MIN_LENGTH:
            print("✗ " + t("Too short: nothing was changed."), file=sys.stderr)
            return 2
        if getpass.getpass(t("Again: ")) != first:
            print("✗ " + t("They are different: nothing was changed."), file=sys.stderr)
            return 2
    except (EOFError, KeyboardInterrupt):
        print(file=sys.stderr)
        return 1
    print(t("✓ Password stored (only its hash, in {0}). The app asks for it from its next start, on this computer "
            "too.", store(first)))
    return 0
