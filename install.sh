#!/bin/sh
# HEPmate installer for Linux and macOS.
#
#   curl -LsSf https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.sh | sh
#
# It installs uv (Astral's Python manager, in your home folder, no administrator rights) if it is missing, then
# HEPmate with its own Python (uv downloads one if needed), and finally runs `hepmate install`, which asks three
# questions and prepares your work folder. Nothing else on the system is changed. Run it again to update.
#
# Options for experts (environment variables):
#   HEPMATE_VERSION  which version: a release (e.g. 1.0.0), "latest" (the default: the latest release on GitHub)
#                    or "main" (the development version)
#   HEPMATE_SOURCE   where to get HEPmate instead: an archive URL, a git+https URL, or a local folder
#   HEPMATE_PYTHON   Python version for HEPmate (default 3.12)
# Arguments after `sh -s --` go to `hepmate install`, e.g.  ... | sh -s -- --yes --for claude
set -eu

REPO="hepmate-lab/hepmate"
ARCHIVES="https://github.com/$REPO/archive/refs"
MAIN_SOURCE="$ARCHIVES/heads/main.tar.gz"
VERSION="${HEPMATE_VERSION:-latest}"
PYVER="${HEPMATE_PYTHON:-3.12}"

say() { printf '%s\n' "$*"; }
fail() { printf 'HEPmate: %s\n' "$*" >&2; exit 1; }
fetch() {
  if command -v curl >/dev/null 2>&1; then curl -fsSL "$1"
  elif command -v wget >/dev/null 2>&1; then wget -qO- "$1"
  else return 1; fi
}

say ""
say "HEPmate installer"
say ""

# Which HEPmate: HEPMATE_SOURCE if given; else a release (the latest one by default, from GitHub's API) or main.
# While the repository has no release yet, "latest" falls back to main.
if [ -n "${HEPMATE_SOURCE:-}" ]; then
  SOURCE="$HEPMATE_SOURCE"
elif [ "$VERSION" = "main" ]; then
  SOURCE="$MAIN_SOURCE"
  say "Version: main (the development version)"
elif [ "$VERSION" = "latest" ]; then
  TAG="$(fetch "https://api.github.com/repos/$REPO/releases/latest" 2>/dev/null \
         | grep -o '"tag_name":[[:space:]]*"[^"]*"' | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/' || true)"
  if [ -n "$TAG" ]; then
    SOURCE="$ARCHIVES/tags/$TAG.tar.gz"
    say "Version: $TAG (the latest release)"
  else
    SOURCE="$MAIN_SOURCE"
    say "Version: main (no release was found on GitHub)"
  fi
else
  TAG="v${VERSION#v}"
  SOURCE="$ARCHIVES/tags/$TAG.tar.gz"
  say "Version: $TAG"
fi

# a local folder or file becomes a file:// address
if [ -e "$SOURCE" ]; then
  if [ -d "$SOURCE" ]; then SOURCE="file://$(cd "$SOURCE" && pwd)"
  else SOURCE="file://$(cd "$(dirname "$SOURCE")" && pwd)/$(basename "$SOURCE")"; fi
fi

# 1. uv
UV="$(command -v uv 2>/dev/null || true)"
if [ -z "$UV" ] && [ -x "$HOME/.local/bin/uv" ]; then UV="$HOME/.local/bin/uv"; fi
if [ -z "$UV" ] && [ -x "$HOME/.cargo/bin/uv" ]; then UV="$HOME/.cargo/bin/uv"; fi
if [ -z "$UV" ]; then
  say "Step 1 of 3: installing uv (it installs and updates HEPmate and its Python) ..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- https://astral.sh/uv/install.sh | sh
  else
    fail "neither curl nor wget is available to download uv"
  fi
  for c in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    if [ -x "$c" ]; then UV="$c"; break; fi
  done
  [ -n "$UV" ] || fail "uv was installed but not found; open a new terminal and run this again"
else
  say "Step 1 of 3: uv is already installed ($UV)"
fi

# 2. HEPmate in its own environment (the app's packages, Gradio, are added by 'hepmate install' if the app is chosen)
say "Step 2 of 3: installing HEPmate (this can take a few minutes the first time) ..."
"$UV" tool install --force --reinstall-package hepmate --refresh-package hepmate --python "$PYVER" "hepmate @ $SOURCE" \
  || fail "the installation of HEPmate failed (see the messages above)"
BINDIR="$("$UV" tool dir --bin)"
BIN="$BINDIR/hepmate"
[ -x "$BIN" ] || fail "HEPmate was installed but $BIN is missing"
# Make 'hepmate' available in new terminals. 'uv tool update-shell' does nothing when the folder is already on the
# PATH of this shell (beta test, 7 Dec 2026: then a new terminal did not find hepmate), so it runs with that folder
# taken out of PATH; it adds the line to the shell's startup files only if it is not there yet.
PATH_WITHOUT="$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$BINDIR" | paste -s -d: - || true)"
UPD_RC=0
UPD_OUT="$(PATH="$PATH_WITHOUT" "$UV" tool update-shell 2>&1)" || UPD_RC=$?
if [ "$UPD_RC" -eq 0 ]; then
  [ -n "$UPD_OUT" ] && say "$UPD_OUT"
elif printf '%s' "$UPD_OUT" | grep -q "already up-to-date"; then
  say "  The shell's startup files already put $BINDIR on the PATH."
else
  say "$UPD_OUT"
  say "  (could not update the shell's startup files: see the lines printed at the end)"
fi

# 3. the questions (read from the terminal: standard input is this script when it comes through a pipe)
say "Step 3 of 3: preparing your work folder"
RC=0
if [ $# -gt 0 ]; then
  "$BIN" install "$@" || RC=$?
elif (exec </dev/tty) 2>/dev/null; then
  "$BIN" install </dev/tty || RC=$?
else
  "$BIN" install --yes || RC=$?
fi

say ""
say "The command 'hepmate' works in terminals opened from now on. In this terminal, or if a new terminal"
say "says 'hepmate: command not found', run:"
say ""
if [ -f "$BINDIR/env" ]; then
  say "    . \"$BINDIR/env\""
else
  say "    export PATH=\"$BINDIR:\$PATH\""
fi
say ""
say "and, to make it permanent, add that line at the end of ~/.bashrc (bash) or ~/.zshrc (zsh)."
# what must not be missed (the app not set up, ...) once more, as the last lines
WARN="$("$BIN" install --last-warnings 2>/dev/null || true)"
if [ -n "$WARN" ]; then
  say ""
  say "$WARN"
fi
exit $RC
