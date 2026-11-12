#!/bin/sh
# Starts the FrED GUI with the data logger, IG-028 (Teensy) and frame logger on the Pi.
# Output in ./retrieval/: session_<stamp>.csv + .meta.json, ig_stream_<stamp>.csv, frames_<stamp>/, frames_<stamp>.csv
# Env: IG_PORT IG_CALIBRATION IG_DISABLE=1 IG_NO_COMPARE=1 FRAMES_PERIOD_S=1.0 FRAMES_DISABLE=1 FRAMES_MIN_FREE_MB=1000
cd "$(dirname "$0")" || exit 1

PORT="${IG_PORT:-$(ls /dev/ttyACM* 2>/dev/null | head -n 1)}"
if [ -n "$PORT" ]; then
    echo "[run_fred] Teensy port: $PORT"
else
    echo "[run_fred] no /dev/ttyACM* found: the GUI will run without the IG sensor (plug the Teensy in and it reconnects)"
fi
[ -f ig_calibration.json ] || echo "[run_fred] ig_calibration.json missing: the sensor will log mV only"

exec python3 data_retrieval.py "$@"
