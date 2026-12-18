"""Saved conversations of ``hepmate ui``.

Each conversation is one JSON file in ``<work folder>/.hepmate-assistant/conversations/<id>.json``, rewritten
(atomically) after every turn:

* ``messages``: the conversation as the language model sees it (OpenAI format, without the system prompt, which is
  rebuilt when the conversation is reopened, so a reopened conversation follows the current CLAUDE.md);
* ``chat``: what the interface shows (Gradio ``Chatbot`` messages, with the collapsible tool blocks);
* ``title`` (the first line of the first message, cut; written by the code, not by the language model, so nothing
  leaves the computer for it), ``created``, ``updated`` (seconds since the epoch), ``llm`` (the language model of
  the last turn) and ``model_file`` (the model file last mentioned to the assistant).

The files stay on this computer. ``hepmate clean`` and ``hepmate reset`` do not touch them (hidden folder).
"""
import json
import os
import re
import secrets
import tempfile
import time
from pathlib import Path

FORMAT = 1
TITLE_CHARS = 60
_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")


def folder(root):
    return Path(root) / ".hepmate-assistant" / "conversations"


def new_id(now=None):
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "-" + secrets.token_hex(2)


def title_of(text):
    """First non-empty line of a message, cut to TITLE_CHARS characters."""
    line = next((x.strip() for x in str(text or "").splitlines() if x.strip()), "")
    return line if len(line) <= TITLE_CHARS else line[:TITLE_CHARS - 1].rstrip() + "…"


class Store:
    def __init__(self, root):
        self.dir = folder(root)

    def path(self, cid):
        if not _ID.match(str(cid)):                    # an id from the interface never becomes a path elsewhere
            raise ValueError(f"not a conversation id: {cid!r}")
        return self.dir / f"{cid}.json"

    def save(self, conv):
        """Write a conversation dict (atomically: temporary file, then rename)."""
        self.dir.mkdir(parents=True, exist_ok=True)
        data = dict(conv, format=FORMAT)
        p = self.path(data["id"])
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=self.dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1, default=str)
            os.replace(tmp, p)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return p

    def load(self, cid):
        """The conversation dict; raises OSError or ValueError."""
        d = json.loads(self.path(cid).read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not isinstance(d.get("messages"), list) or not isinstance(d.get("chat"), list):
            raise ValueError(f"{cid}: not a saved conversation")
        return d

    def delete(self, cid):
        try:
            self.path(cid).unlink()
            return True
        except FileNotFoundError:
            return False

    def list(self):
        """[{id, title, created, updated, llm, turns}] of the saved conversations, the most recently used first.
        Unreadable files are skipped."""
        out = []
        if not self.dir.is_dir():
            return out
        for p in self.dir.glob("*.json"):
            if not _ID.match(p.stem):
                continue
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                out.append({"id": p.stem, "title": str(d.get("title") or ""), "created": float(d.get("created", 0)),
                            "updated": float(d.get("updated", 0)), "llm": d.get("llm"),
                            "turns": sum(1 for m in d.get("messages", []) if m.get("role") == "user")})
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        out.sort(key=lambda c: (c["updated"], c["id"]), reverse=True)
        return out
