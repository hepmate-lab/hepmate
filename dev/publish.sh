#!/bin/sh
# Make the public commit of a release in a clone of the public repository; nothing is pushed.
#
#   sh dev/publish.sh VERSION [PUBLIC_CLONE]       (from a clone of hepmate-dev, on the commit of the release)
#
# The public repository (hepmate-lab/hepmate) holds one commit per release: the tree of `git archive` of the
# release commit of hepmate-dev, which leaves out what .gitattributes marks export-ignore (the diary). The script
# checks that the version is set, replaces every file of the public clone by that tree and commits "HEPmate VERSION".
# It makes no tag: the tag comes after the checks of GitHub Actions on that commit, with the command printed at the
# end. If they fail, correct it in hepmate-dev and run this script again. See dev/releasing.md.
set -eu
V="${1:?usage: sh dev/publish.sh VERSION [PUBLIC_CLONE]}"
DEV="$(git rev-parse --show-toplevel)"
PUB="${2:-$DEV/../hepmate-public}"
cd "$DEV"
[ -z "$(git status --porcelain)" ] || { echo "publish: the clone of hepmate-dev has uncommitted changes" >&2; exit 1; }
grep -q "^__version__ = \"$V\"$" hepmate/__init__.py || { echo "publish: hepmate/__init__.py is not $V" >&2; exit 1; }
grep -q "^version: $V$" CITATION.cff || { echo "publish: CITATION.cff is not $V" >&2; exit 1; }
[ -d "$PUB/.git" ] || git clone -q https://github.com/hepmate-lab/hepmate.git "$PUB"
git -C "$PUB" pull -q --ff-only
if git -C "$PUB" rev-parse -q --verify "refs/tags/v$V" >/dev/null; then
  echo "publish: the public clone already has the tag v$V" >&2; exit 1
fi
git -C "$PUB" rm -rq --ignore-unmatch .
git archive HEAD | tar -x -C "$PUB"
[ ! -e "$PUB/dev/open-issues.md" ] || { echo "publish: the diary is in the tree; check .gitattributes" >&2; exit 1; }
git -C "$PUB" add -A
git -C "$PUB" commit -qm "HEPmate $V"
SHA="$(git -C "$PUB" rev-parse HEAD)"
echo "Done in $PUB (not pushed). Look at it with:"
echo "    git -C $PUB show --stat HEAD"
echo "1. Push the commit, without a tag (nobody gets it yet: the installer takes the latest release):"
echo "    git -C $PUB push origin main"
echo "2. Run the tests on every system and wait until they are green (they are free in the public repository):"
echo "    https://github.com/hepmate-lab/hepmate/actions/workflows/tests.yml  ->  Run workflow"
echo "3. Only then, tag that commit and push the tag:"
echo "    git -C $PUB tag -a v$V -m \"HEPmate $V\" $SHA"
echo "    git -C $PUB push origin v$V"
echo "4. Make the GitHub release of v$V (dev/releasing.md)."
