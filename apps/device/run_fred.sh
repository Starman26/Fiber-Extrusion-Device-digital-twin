#!/bin/sh
# One command for the whole run on the Pi: the FrED GUI, the data logger and the Keyence IG-028 through the Teensy.
#   ./run_fred.sh
# Everything is written to ./retrieval/: session_<stamp>.csv (+ .meta.json), ig_stream_<stamp>.csv (100 Hz sensor),
# frames_<stamp>/ (raw + binary PNG of the measured camera frames, while Start Camera Feed is on) with its index
# frames_<stamp>.csv and, when the GUI is closed, the camera-vs-IG comparison (set IG_NO_COMPARE=1 to skip it).
# Options through the environment:  IG_PORT=/dev/ttyACM0  IG_CALIBRATION=/path/ig_calibration.json  IG_DISABLE=1
#                                   FRAMES_PERIOD_S=1.0 (seconds between frames, 0 = all)  FRAMES_DISABLE=1  FRAMES_MIN_FREE_MB=1000
cd "$(dirname "$0")" || exit 1

PORT="${IG_PORT:-$(ls /dev/ttyACM* 2>/dev/null | head -n 1)}"
if [ -n "$PORT" ]; then
    echo "[run_fred] Teensy port: $PORT"
else
    echo "[run_fred] no /dev/ttyACM* found: the GUI will run without the IG sensor (plug the Teensy in and it reconnects)"
fi
[ -f ig_calibration.json ] || echo "[run_fred] ig_calibration.json missing: the sensor will log mV only"

exec python3 data_retrieval.py "$@"
