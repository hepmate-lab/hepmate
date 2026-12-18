#!/bin/sh
# The real installation from this checkout, as a user would make it (CI: Linux at every pull request, macOS on
# demand). install.sh installs uv if needed, HEPmate with its own Python, and runs 'hepmate install'.
#   1. Claude Code only: the last line must say that the app was not set up, with the command that adds it;
#   2. that command: the app is added (Gradio in HEPmate's environment, the launcher), Claude Code is kept;
#   3. hepmate doctor --quick answers; on macOS, the application bundle is checked.
set -eu
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="${RUNNER_TEMP:-/tmp}/hepmate-install-check"
rm -rf "$WORK"
fail() { printf 'check_install: %s\n' "$*" >&2; exit 1; }

echo "== 1. install.sh with Claude Code only"
HEPMATE_SOURCE="$REPO" sh "$REPO/install.sh" --yes --for claude --folder "$WORK" --language en > "$WORK.out1" 2>&1 \
  || { cat "$WORK.out1"; fail "install.sh failed"; }
cat "$WORK.out1"
LAST="$(grep -v '^[[:space:]]*$' "$WORK.out1" | tail -n 1)"
printf '%s' "$LAST" | grep -q "^⚠ The app (HEPmate in the browser) was not set up" || fail "the last line is not the app warning"
[ -f "$WORK/CLAUDE.md" ] || fail "no CLAUDE.md in the work folder"

UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
BIN="$("$UV" tool dir --bin)/hepmate"
[ -x "$BIN" ] || fail "$BIN is missing"

echo "== 2. the command of the warning"
ADD="$(printf '%s' "$LAST" | sed 's/.*To add it to this work folder: //')"
case "$ADD" in *"install --for ui,claude --folder"*" --yes") ;; *) fail "unexpected command: $ADD" ;; esac
"$BIN" install --yes --for ui,claude --folder "$WORK" --language en || fail "adding the app failed"
"$("$UV" tool dir)/hepmate/bin/python" -c "import gradio, keyring" || fail "Gradio is not in HEPmate's environment"
[ -f "$WORK/CLAUDE.md" ] || fail "CLAUDE.md was removed when the app was added"
[ -z "$("$BIN" install --last-warnings)" ] || fail "warnings left after adding the app"
"$BIN" ui --help > /dev/null || fail "hepmate ui --help failed"

echo "== 3. doctor"
"$BIN" doctor --quick --json --workspace "$WORK" > "$WORK.doctor.json" || true
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(len(d['checks']), 'checks')" "$WORK.doctor.json" \
  || fail "doctor did not answer with JSON"

if [ "$(uname -s)" = "Darwin" ]; then
  echo "== macOS: the application bundle"
  APP="$HOME/Applications/HEPmate.app"
  [ -x "$APP/Contents/MacOS/HEPmate" ] || fail "no executable in $APP"
  plutil -lint "$APP/Contents/Info.plist" || fail "Info.plist is not valid"
  grep -q "/opt/homebrew/bin" "$APP/Contents/MacOS/HEPmate" || fail "the app does not extend the PATH"
  grep -q "'$WORK'" "$APP/Contents/MacOS/HEPmate" || grep -q "$WORK" "$APP/Contents/MacOS/HEPmate" || fail "the app does not start this work folder"
  [ -f "$APP/Contents/Resources/hepmate.icns" ] || echo "check_install: no icon (sips could not convert it)"
fi
echo "check_install: all good"
