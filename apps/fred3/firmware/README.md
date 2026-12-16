# ESP32 firmware fix: report the PID outputs

The stock `EduFrED_V3.0_ESP32.ino` sends `heat_duty` and `motor_duty` in its STATUS packet, but they only hold the
**open-loop** values (`handleSetHeater` / `handleSetSpooler`). The temperature and spooler PIDs write the PWM pin
directly and never store their output, so in closed loop the GUI and the session CSV see a stale number (usually 0).
For the digital twin the closed-loop duties are essential (heater power, spool load, fault masking).

`EduFrED_V3.0_ESP32_twin/EduFrED_V3.0_ESP32_twin.ino` is the stock firmware with four lines added (marked `TWIN FIX`):

| Where | Line |
|---|---|
| `PIDTempTask`, after `ledcWrite(Heat, ...)` | `heatDuty = (uint8_t)output_Temp;` |
| `PIDMotorTask`, after `ledcWrite(DCMOTOR, ...)` | `motorDuty = (int)output_Motor;` |
| `handleSetTemperaturePID`, PID turned off | `heatDuty = 0;` |
| `handleSetMotorPID`, PID turned off | `motorDuty = 0;` |

Besides those four lines, `stepperFeed->runForward()` became `runBackward()` in the extruder task (the feed motor of
the machine this was built on turned the wrong way); undo that one line if your extruder then runs backwards.

The packet format does not change (still 28 bytes), so the stock FrED 3.0 GUI keeps working with it. `protocol.h` and
`packet_parser.h` are unchanged copies. Flash it with the same Arduino IDE setup as the stock firmware
(ESP32 core + FastAccelStepper).

Without the fix everything else works; only `heater_duty_pct` / `spooler_duty_pct` are wrong in closed loop
(the session `.meta.json` says so in `duty_note`).

# Fault layer (PACKET_SET_FAULT, 0x18)

The `_twin` firmware can play a fault inside the ESP32, where the real fault would enter, for the fault library of
the study (`twin/faults/catalog.py`, F1-F11). Everything it adds is marked `FAULT LAYER` in the `.ino`:

| Fault | Where it acts |
|---|---|
| heater power loss, supply sag | heater PWM scaled after the PID output limit (fractions of a count carried between 200 ms cycles) |
| spool load, weak drive, supply sag | motor PWM minus a constant, or scaled, after the limit |
| encoder count loss and read errors | counts dropped before the speed is computed; a sample in N reads x1.5-x4 |
| thermistor bias | added to the reading before the filter and the PID, and in STATUS (0 to 20 C, never negative) |
| feeder slip, feed surging | stepper speed scaled; surging = low for a third of each period, high for the rest |
| fan failure | fan PWM scaled |

STATUS keeps reporting the controller's own commands (`heatDuty`, `motorDuty`, `fanDuty`, extruder rpm): the operator
sees what the controller asked for. STATUS flag bit 5 is set while a fault is active (still 28 bytes: the stock GUI
ignores the bit). Heater and motor faults act in closed loop only; in open loop the Pi scales the duty it sends.

A fault ends by itself on a clear packet, `STOP_ALL`, a communication loss (safe state), its maximum time (at most
600 s) or the true temperature passing 160 C. With no fault active every output is the stock firmware's. Packet
layout: comment above `handleSetFault`; the Pi side is `CommandManager.set_fault` and `python/twin/faults.py`
(`FIRMWARE`). A stock firmware answers the packet with NACK and the Pi falls back to emulating the faults itself.

Needs FastAccelStepper with `setSpeedInMilliHz` (the fault speeds are fractions of a Hz).

**Compiles (esp32 core 3.3.12, FastAccelStepper 2.0.2); not run on an ESP32 yet.** `python tests/test_fault_layer.py` checks the packet layout against the
`.ino` and the behaviour on the simulated ESP32 (`python/twin/fake_hw.py`), not the firmware itself. First test on the
machine, in this order, heater cold and no fiber:

1. Flash, start the GUI: everything must behave as before (no fault active).
2. `spool_friction` with the spool at 30 rpm in closed loop: reported duty rises, rpm holds. Then `supply_sag`.
3. `thermistor_drift` at room temperature with the temperature PID on at a low set-point: the reading jumps +8 C.
4. `feeder_slip` and `feed_surging` with the extruder turning in the air: listen/watch the speed change every 20/40 s.
5. `fan_failure`: fans stop, the GUI still shows the commanded duty.
6. Let one fault run past its maximum time and pull the USB cable during another: both must clear.
