"""Digital twin support built into the FrED 3.0 GUI.

    hooks.py           STATUS / command hooks called by serial_manager.py and command_manager.py (no Qt, no other deps)
    runtime.py         started by main.py: recorder, twin link, control, faults, IG, frames
    recorder.py        session_<stamp>.csv + .meta.json at 10 Hz (the columns of twin/contract.json)
    link.py            TCP server for the twin (port 5555, one JSON object per line)
    control.py         remote setpoints, phase labels, remote stop, status
    faults.py          physical fault injection
    duty.py            closed-loop heater duty when the stock firmware does not report it
    buttons.py         the two permission buttons and the status line on the main page
    camera_measure.py  our fiber width model (fiber_width.py) inside CameraProcessor.process_frame
    ig_sensor.py       Keyence IG-028 through the Teensy
    frame_logger.py    camera frames saved next to the session CSV
    fake_hw.py         simulated ESP32, camera and IG (FRED3_FAKE=1 or --fake)
"""
