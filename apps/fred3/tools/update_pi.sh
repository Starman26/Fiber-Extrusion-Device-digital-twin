#!/bin/sh
# Updates the FrED 3.0 side on the Raspberry Pi from GitHub: the GUI with the twin link (apps/fred3) and the ORION
# plugin (apps/fred3/orion-plugin), in a sparse clone of the twin repository (apps/fred3/README.md, "Update on the Pi").
#
#   sh apps/fred3/tools/update_pi.sh            pull, then install what changed
#   sh apps/fred3/tools/update_pi.sh --check    only show what is new on GitHub
#   sh apps/fred3/tools/update_pi.sh --restart  also restart the services named in FRED3_SERVICE / ORION_SERVICE
#   sh apps/fred3/tools/update_pi.sh --plugin   reinstall the plugin even if it did not change
#
# The Python of the bridge: ORION_PYTHON, else the pipx venv of orion-bridge, else the one behind the `orion` command.
set -eu

CHECK=0
RESTART=0
FORCE_PLUGIN=0
for arg in "$@"; do
    case "$arg" in
        --check) CHECK=1 ;;
        --restart) RESTART=1 ;;
        --plugin) FORCE_PLUGIN=1 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
done

HERE=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(git -C "$HERE" rev-parse --show-toplevel)
PLUGIN="$HERE/orion-plugin"
cd "$REPO"

say() { printf '\n== %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

git lfs version >/dev/null 2>&1 || fail "git-lfs is missing (the GUI images are in Git LFS): sudo apt install git-lfs && git lfs install"

say "GitHub"
git fetch --quiet
UPSTREAM=$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}')
NEW=$(git log --oneline "HEAD..$UPSTREAM" -- apps/fred3)
if [ -z "$NEW" ]; then echo "nothing new for the FrED in $UPSTREAM"; else echo "$NEW"; fi
[ "$CHECK" = 1 ] && exit 0

LOCAL=$(git status --porcelain --untracked-files=no -- apps/fred3)
[ -z "$LOCAL" ] || fail "files of apps/fred3 were changed on this Pi; keep or undo them first:
$LOCAL"

OLD=$(git rev-parse HEAD)
git pull --ff-only --quiet || fail "git pull --ff-only did not apply (this Pi's branch went its own way)"
git lfs pull --include "apps/fred3/images/*"
HEAD_NOW=$(git rev-parse HEAD)
changed() { [ "$OLD" != "$HEAD_NOW" ] && ! git diff --quiet "$OLD" "$HEAD_NOW" -- "$1"; }

say "GUI ($HERE)"
if [ ! -x "$HERE/.venv/bin/python" ]; then
    echo "no .venv yet: creating it"
    python3 -m venv "$HERE/.venv"
    "$HERE/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
elif changed apps/fred3/requirements.txt; then
    echo "requirements.txt changed: installing"
    "$HERE/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
else
    echo "libraries unchanged"
fi

say "ORION plugin"
BRIDGE_PY=${ORION_PYTHON:-}
if [ -z "$BRIDGE_PY" ] && [ -x "$HOME/.local/share/pipx/venvs/orion-bridge/bin/python" ]; then
    BRIDGE_PY="$HOME/.local/share/pipx/venvs/orion-bridge/bin/python"
fi
if [ -z "$BRIDGE_PY" ] && command -v orion >/dev/null 2>&1; then
    BRIDGE_PY=$(head -n 1 "$(command -v orion)" | sed 's/^#! *//')
fi
WANT=$(sed -n 's/^version *= *"\(.*\)"/\1/p' "$PLUGIN/pyproject.toml" | head -n 1)
if [ -z "$BRIDGE_PY" ] || [ ! -x "$BRIDGE_PY" ]; then
    echo "orion-bridge not found (set ORION_PYTHON to its Python): plugin $WANT not installed"
else
    HAVE=$("$BRIDGE_PY" -c "import importlib.metadata as m; print(m.version('orion-bridge-fred3'))" 2>/dev/null || echo none)
    if [ "$FORCE_PLUGIN" = 1 ] || [ "$HAVE" != "$WANT" ] || changed apps/fred3/orion-plugin; then
        "$BRIDGE_PY" -m pip install --quiet --disable-pip-version-check --no-deps --force-reinstall "$PLUGIN"
        echo "installed $WANT (was $HAVE) into $BRIDGE_PY"
    else
        echo "$HAVE, unchanged"
    fi
fi

say "Done"
if [ "$OLD" = "$HEAD_NOW" ]; then echo "already up to date ($(git log -1 --format='%h %s' -- apps/fred3))"
else git log --oneline "$OLD..$HEAD_NOW" -- apps/fred3; fi
if [ "$RESTART" = 1 ]; then
    for unit in ${FRED3_SERVICE:-} ${ORION_SERVICE:-}; do
        systemctl --user restart "$unit" 2>/dev/null || sudo systemctl restart "$unit"
        echo "restarted $unit"
    done
    [ -n "${FRED3_SERVICE:-}${ORION_SERVICE:-}" ] || echo "--restart: set FRED3_SERVICE and/or ORION_SERVICE to the unit names"
else
    echo "Restart the GUI ($HERE/.venv/bin/python main.py) and the bridge for the new code to run."
fi
