#!/bin/sh
# The `fred` command of the Raspberry Pi (installed in ~/.local/bin by update_pi.sh; apps/fred3/README.md).
#
#   fred                 the FrED GUI with the twin link, and the ORION bridge beside it (stops when the GUI closes)
#   fred gui [args]      only the GUI (main.py arguments pass through)
#   fred fake            the GUI with simulated ESP32, camera and IG, no bridge
#   fred orion           only the ORION bridge, in this terminal
#   fred update [opts]   update from GitHub (update_pi.sh: --check, --plugin, --restart)
#
# Settings, optional, in ~/.config/fred3-twin/fred.env (shell syntax) or the environment:
#   FRED_ORION=0                 never start the bridge
#   FRED_ORION_PROFILE=<name>    the bridge profile to start (orion --list); empty: the default one
set -eu

SELF=$(readlink -f "$0")
HERE=$(cd "$(dirname "$SELF")/.." && pwd)
PY="$HERE/.venv/bin/python"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/fred3-twin/fred.env"
LOG="$HOME/.orion/logs/fred3_bridge.log"
BRIDGE=""
if [ -f "$CONF" ]; then . "$CONF"; fi

need_venv() {
    [ -x "$PY" ] || { echo "no $HERE/.venv yet: run 'fred update' first" >&2; exit 1; }
}

on_screen() {
    if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then export DISPLAY=:0; fi
}

orion_cmd() {
    if [ -n "${ORION_PYTHON:-}" ] && [ -x "$(dirname "$ORION_PYTHON")/orion" ]; then echo "$(dirname "$ORION_PYTHON")/orion"
    elif [ -x "$HOME/.orion-bridge/bin/orion" ]; then echo "$HOME/.orion-bridge/bin/orion"
    elif command -v orion >/dev/null 2>&1 && [ -f "$(command -v orion)" ]; then command -v orion
    elif [ -x "$HOME/.local/bin/orion" ]; then echo "$HOME/.local/bin/orion"
    fi
}

orion_args() {
    if [ -n "${FRED_ORION_PROFILE:-}" ]; then echo "-c $FRED_ORION_PROFILE --start"; else echo "--start"; fi
}

stop_bridge() {
    if [ -n "$BRIDGE" ] && kill -0 "$BRIDGE" 2>/dev/null; then
        kill "$BRIDGE" 2>/dev/null || true
        echo "ORION bridge stopped"
    fi
}

gui() {
    need_venv
    on_screen
    cd "$HERE"
    "$PY" main.py "$@"
}

CMD=${1:-}
[ $# -gt 0 ] && shift
case "$CMD" in
    "")
        ORION=$(orion_cmd)
        if [ "${FRED_ORION:-1}" = 0 ]; then echo "FRED_ORION=0: without ORION"
        elif [ -z "$ORION" ]; then echo "orion-bridge is not installed: without ORION"
        else
            mkdir -p "$(dirname "$LOG")"
            # shellcheck disable=SC2046
            "$ORION" $(orion_args) </dev/null >>"$LOG" 2>&1 &
            BRIDGE=$!
            trap stop_bridge EXIT
            trap 'exit 130' INT TERM
            echo "ORION bridge started (log: $LOG); it connects once the GUI is up"
        fi
        gui
        ;;
    gui) gui "$@" ;;
    fake) gui --fake "$@" ;;
    orion)
        ORION=$(orion_cmd)
        [ -n "$ORION" ] || { echo "orion-bridge is not installed" >&2; exit 1; }
        # shellcheck disable=SC2046
        exec "$ORION" $(orion_args)
        ;;
    update) exec sh "$HERE/tools/update_pi.sh" "$@" ;;
    -h|--help|help) sed -n '2,12p' "$SELF" | sed 's/^# \{0,1\}//' ;;
    *) echo "unknown command: $CMD (fred help)" >&2; exit 2 ;;
esac
