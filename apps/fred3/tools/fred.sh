#!/bin/sh
# The `fred` command of the Raspberry Pi (installed in ~/.local/bin by update_pi.sh; apps/fred3/README.md).
#
#   fred                 the FrED GUI with the twin link, and the ORION bridge beside it (stops when the GUI closes)
#   fred gui [args]      only the GUI (main.py arguments pass through)
#   fred fake            the GUI with simulated ESP32, camera and IG, no bridge
#   fred orion           only the ORION bridge, in this terminal
#   fred id              the ORION id of this FrED (the device to follow in the Digital Twin over MCP)
#   fred update [opts]   update from GitHub (update_pi.sh: --check, --plugin, --restart)
#
# The ORION id is fred-<last 8 hex of this Pi's serial number>, set on the profile's fred3 device before the bridge
# starts (tools/fred_orion_id.py), so two Pis never register the same id; the
# bridge profile it creates when the Pi has none has the same name.
#
# Settings, optional, in ~/.config/fred3-twin/fred.env (shell syntax) or the environment:
#   FRED_ORION=0                 never start the bridge
#   FRED_ORION_EDGE=<edge>       join this edge your team already exposed in (n) Soul (its name, display name or
#                                lab_id) as one more device; needs `orion login`; when it cannot be used, the Pi's own
#                                profile below is started instead (never both: one id on two bridges is refused)
#   FRED_ORION_PROFILE=<name>    the bridge profile to start (orion --list); empty: the default one
#   FRED_ORION_ID=<id>           use this id instead of the one from the Pi's serial number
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

bridge_py() {
    shebang=$(head -n 1 "$(readlink -f "$1")" | sed 's/^#! *//')
    if [ -x "$shebang" ]; then echo "$shebang"; elif [ -x "$(dirname "$1")/python" ]; then echo "$(dirname "$1")/python"; fi
}

id_tool() {
    "$(bridge_py "$ORION")" "$HERE/tools/fred_orion_id.py" "$@"
}

# "profile<TAB>id" this Pi registers with, after setting it on that profile; empty when it could not be set
orion_id() {
    want=${FRED_ORION_ID:-}
    if [ -z "$want" ]; then
        got=$(id_tool pi) || { echo "ORION id: ${got#!}" >&2; return 0; }
        want=$(printf '%s' "$got" | cut -f2)
    fi
    out=$(id_tool ensure "$want" "${FRED_ORION_PROFILE:-}" "${FRED_ORION_EDGE:-}") || { echo "ORION id not set: ${out#!}" >&2; return 0; }
    profile=$(printf '%s' "$out" | cut -f2)
    change=$(printf '%s' "$out" | cut -f4)
    [ "$change" = unchanged ] || echo "ORION: fred3 device of profile '$profile' $change" >&2
    printf '%s\t%s\n' "$profile" "$want"
}

# What ORION answered for that id, from the bridge log (lines written after offset $2)
watch_registration() {
    i=0
    while [ $i -lt 120 ] && kill -0 "$BRIDGE" 2>/dev/null; do
        sleep 1
        i=$((i + 1))
        new=$(tail -c +"$(($2 + 1))" "$LOG" 2>/dev/null || true)
        case "$new" in
            *"[$1] registered as"*)
                echo "ORION: '$1' is online. Follow it in the Digital Twin over MCP as: $1"; return 0 ;;
            *"'$1' already registered under a different bridge"*)
                echo "ORION REFUSED '$1': another bridge is online with that id. Set another one in $CONF: FRED_ORION_ID=<id>"
                return 0 ;;
            *"[$1] server rejected the connection"*)
                echo "ORION rejected '$1' (login? run: orion login). Details: $LOG"; return 0 ;;
        esac
    done
    kill -0 "$BRIDGE" 2>/dev/null && echo "ORION: no answer for '$1' yet; see $LOG"
    return 0
}

orion_args() {
    if [ -n "${FRED_ORION_PROFILE:-}" ]; then echo "--connection=$FRED_ORION_PROFILE --start"; else echo "--start"; fi
}

stop_bridge() {
    [ -z "${WATCHER:-}" ] || kill "$WATCHER" 2>/dev/null || true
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
            GOT=$(orion_id)
            ID=$(printf '%s' "$GOT" | cut -f2)
            if [ -n "$ID" ]; then
                FRED_ORION_PROFILE=$(printf '%s' "$GOT" | cut -f1)
                echo "ORION id of this FrED: $ID (bridge profile: $FRED_ORION_PROFILE)"
            fi
            OFFSET=0
            if [ -f "$LOG" ]; then OFFSET=$(wc -c < "$LOG"); fi
            # shellcheck disable=SC2046
            ORION_LOG_LEVEL=${ORION_LOG_LEVEL:-INFO} "$ORION" $(orion_args) </dev/null >>"$LOG" 2>&1 &
            BRIDGE=$!
            trap stop_bridge EXIT
            trap 'exit 130' INT TERM
            echo "ORION bridge started (log: $LOG); it connects once the GUI is up"
            if [ -n "$ID" ]; then watch_registration "$ID" "$OFFSET" & WATCHER=$!; fi
        fi
        gui
        ;;
    gui) gui "$@" ;;
    fake) gui --fake "$@" ;;
    orion)
        ORION=$(orion_cmd)
        [ -n "$ORION" ] || { echo "orion-bridge is not installed" >&2; exit 1; }
        GOT=$(orion_id)
        if [ -n "$GOT" ]; then
            FRED_ORION_PROFILE=$(printf '%s' "$GOT" | cut -f1)
            echo "ORION id of this FrED: $(printf '%s' "$GOT" | cut -f2) (bridge profile: $FRED_ORION_PROFILE)"
        fi
        # shellcheck disable=SC2046
        exec "$ORION" $(orion_args)
        ;;
    id)
        ORION=$(orion_cmd)
        [ -n "$ORION" ] || { echo "orion-bridge is not installed" >&2; exit 1; }
        GOT=$(orion_id)
        [ -n "$GOT" ] || exit 1
        echo "ORION id of this FrED: $(printf '%s' "$GOT" | cut -f2) (bridge profile: $(printf '%s' "$GOT" | cut -f1))"
        ;;
    update) exec sh "$HERE/tools/update_pi.sh" "$@" ;;
    -h|--help|help) sed -n '2,21p' "$SELF" | sed 's/^# \{0,1\}//' ;;
    *) echo "unknown command: $CMD (fred help)" >&2; exit 2 ;;
esac
