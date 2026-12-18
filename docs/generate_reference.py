"""Generate docs/commands.md from the ``--help`` of every subcommand.

    python docs/generate_reference.py            # rewrite docs/commands.md
    python docs/generate_reference.py --check    # exit 1 if it is out of date (used by the tests)
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).with_name("commands.md")
sys.path.insert(0, str(ROOT))
from hepmate.__main__ import COMMAND_GROUPS  # noqa: E402  (the subcommands by kind, as in `hepmate --help`)
from hepmate.i18n import LANGUAGES  # noqa: E402  (the languages of the interface)

ENV = {**os.environ, "HEPMATE_LANG": "en", "COLUMNS": "100", "PYTHONPATH": str(ROOT)}


def help_of(cmd):
    args = ["--help"] if cmd == "(check)" else [cmd, "--help"]
    p = subprocess.run([sys.executable, "-m", "hepmate", *args], capture_output=True, text=True, cwd=ROOT, env=ENV)
    if p.returncode != 0:
        raise SystemExit(f"hepmate {' '.join(args)} failed:\n{p.stderr}")
    return p.stdout.rstrip()


def render():
    out = ["# Command reference", "",
           "Generated from `--help` by `docs/generate_reference.py`; do not edit by hand.",
           "Every command also accepts `--lang {" + ",".join(LANGUAGES) + "}` (see [index](index.md)).", ""]
    out += ["Commands by kind:", ""]
    for group, names in COMMAND_GROUPS:
        out.append(f"- {group[0].upper() + group[1:]}: " + ", ".join(f"[`{c}`](#hepmate-{c})" for c in names))
    out.append("")
    for group, names in COMMAND_GROUPS:
        out += [f"## {group[0].upper() + group[1:]}", ""]
        for c in names:
            title = "hepmate [check] MODEL.yaml (checks)" if c == "check" else f"hepmate {c}"
            out += [f'<a id="hepmate-{c}"></a>', "", f"### `{title}`", "", "```", help_of("(check)" if c == "check" else c),
                    "```", ""]
    return "\n".join(out)


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        sys.exit(0 if OUT.exists() and OUT.read_text(encoding="utf-8") == text else 1)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT} ({len(text.splitlines())} lines)")
