#!/usr/bin/env bash
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$SRC/../.venv-tests/bin/python"
LOGIN="$SRC/tests/userdata/credentials.json"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
step() { printf '\n==> %s\n' "$*"; }
finish() { printf '\n==> RESULT: %s\n' "$1"; exit "$2"; }

[ -x "$PYTHON" ] || finish "check not done, Python for the tests not found: $PYTHON" 1
[ -f "$LOGIN" ] || finish "check not done, test account login not found: $LOGIN" 1

step "1. New commits from the makers?"
git -C "$SRC" fetch -q upstream || finish "check not done, could not reach the makers' repository" 1
BEHIND="$(git -C "$SRC" rev-list --count htpc..upstream/master)"
echo "$BEHIND new commit(s)"
git -C "$SRC" log --no-merges --date=short --format='  %h %ad %s' htpc..upstream/master

step "2. New VRT MAX app since our last release?"
read -r LAST LAST_DATE < <(git -C "$SRC" for-each-ref --sort=-creatordate --count=1 --format='%(refname:short) %(creatordate:short)' 'refs/tags/htpc-*') || true
"$PYTHON" "$SRC/tests/check_vrt_app.py" "$LAST" "$LAST_DATE"

git clone -q -b htpc "$SRC" "$WORK/source"
ln -s "$LOGIN" "$WORK/source/tests/userdata/credentials.json"
OURS="$(git -C "$WORK/source" rev-parse HEAD)"

if [ "$BEHIND" -gt 0 ]; then
  step "3. Merge the new commits in a temporary copy"
  git -C "$WORK/source" fetch -q "$SRC" refs/remotes/upstream/master
  if ! git -C "$WORK/source" -c user.name=check -c user.email=check@localhost merge -q --no-edit FETCH_HEAD; then
    git -C "$WORK/source" diff --name-only --diff-filter=U
    finish "$BEHIND new commit(s) from the makers, but they conflict with our own changes" 1
  fi
  echo "Merged without conflicts"
fi

step "4. Tests (about a minute)"
if "$PYTHON" "$WORK/source/tests/run_htpc.py"; then
  if [ "$BEHIND" -gt 0 ]; then
    finish "$BEHIND new commit(s) from the makers, ready to merge: all tests pass" 0
  fi
  finish "up to date with the makers, all tests pass" 0
fi

if [ "$BEHIND" -gt 0 ]; then
  step "5. The same tests without the new commits"
  git -C "$WORK/source" checkout -q "$OURS"
  if "$PYTHON" "$WORK/source/tests/run_htpc.py"; then
    finish "do not merge yet, the makers' new commits make tests fail" 1
  fi
  finish "tests fail with and without the makers' new commits" 1
fi
finish "up to date with the makers, but tests fail" 1
