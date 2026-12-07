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
