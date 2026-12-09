"""Starts and stops everything the digital twin needs around the GUI. Used by main.py:

    runtime = TwinRuntime(fake=...)     before FrEDWindow(): fake hardware, recorder, IG, frames, camera model
    window = FrEDWindow()
    runtime.attach(window)              recorder started, twin link, control, faults, the two buttons enabled
    app.exec()
    runtime.shutdown()                  fault cleared, everything saved

Options (environment):
    FRED3_TWIN=0          everything here off: the GUI runs as the original (the two buttons stay disabled)
    FRED3_FAKE=1          simulated ESP32, camera and IG (same as  python main.py --fake)
    FRED3_RESULTS         results folder (default ~/fred3_results)
    TWIN_LINK=0, TWIN_LINK_PORT, TWIN_CONTROL_FROM, FAULT_T_MAX_C
    CAMERA_TWIN=0, CAMERA_METHOD=width|stock, CAMERA_FILTER_TAU_S, FRED3_CALIBRATION
    IG_PORT, IG_DISABLE=1, IG_CALIBRATION, FAKE_IG=0
    FRAMES_DISABLE=1, FRAMES_PERIOD_S, FRAMES_MIN_FREE_MB
    FRED3_DUTY=auto|status|estimate   closed-loop heater duty: STATUS when the firmware reports it, else the Pi replay (duty.py)
Nothing here raises into the GUI: a part that cannot start is printed and left out.
"""
import os
import signal
import threading
import time


def twin_enabled():
    return os.environ.get("FRED3_TWIN", "1") != "0"


def fake_requested(argv=None):
    return os.environ.get("FRED3_FAKE") == "1" or (argv is not None and "--fake" in argv)


class TwinRuntime:
    def __init__(self, fake=False):
        self.fake = bool(fake)
        self.enabled = twin_enabled()
        self.window = None
        self.recorder = None
        self.ig = None
        self.frames = None
        self.link = None
        self.video = None
        self.webcam = None
        self.control = None
        self.faults = None
        self.fake_hw = None
        self._closed = False
        self._tick = None

        if self.fake:
            from . import fake_hw
            fake_hw.install()
            self.fake_hw = fake_hw
        if not self.enabled:
            print("[twin] FRED3_TWIN=0: recorder, twin link and fault injection are off")
            return

        from . import recorder as recorder_module
        self.recorder = recorder_module.Recorder()
        try:
            from . import duty
            duty.install(self.recorder.event)
        except Exception as exc:
            print("[duty] closed-loop duty estimate not started: %s" % exc)
        self._start_ig()
        self._start_camera()

    # ---- before the window exists ------------------------------------------------------------------------------
    def _start_ig(self):
        if os.environ.get("IG_DISABLE") == "1":
            return
        try:
            if self.fake:
                if os.environ.get("FAKE_IG", "1") != "0":
                    self.ig = self.fake_hw.FakeIG(self.recorder.stamp, self.recorder.out_dir).start()
            else:
                from . import ig_sensor
                ig = ig_sensor.IGSensor(stamp=self.recorder.stamp, out_dir=self.recorder.out_dir)
                if ig.start() is not None:
                    self.ig = ig
                    threading.Thread(target=_report_ig, args=(ig,), daemon=True).start()
        except Exception as exc:
            print("[ig_sensor] not started: %s" % exc)
        self.recorder.ig = self.ig

    def _start_camera(self):
        try:
            from . import camera_measure
            if not camera_measure.enabled():
                self.recorder.camera_method = "gui"
                print("[camera] CAMERA_TWIN=0: the GUI's own measurement is used, width columns stay empty")
                return
            from python.hardware.camera_processor import CameraProcessor
            try:
                from . import frame_logger
                if frame_logger.enabled():
                    self.frames = frame_logger.FrameLogger(self.recorder.stamp, self.recorder.out_dir,
                                                           t0=self.recorder.t0, ig=self.ig)
            except Exception as exc:
                print("[frames] frame logger unavailable: %s" % exc)
            self.recorder.camera_method = camera_measure.enable(CameraProcessor, self.frames)
            if self.frames is not None:
                self.frames.start()
                self.recorder.frames = self.frames
        except Exception as exc:
            self.recorder.camera_method = "gui"
            print("[camera] twin width model not started: %s" % exc)

    # ---- once the window exists (GUI thread) -------------------------------------------------------------------
    def attach(self, window):
        self.window = window
        if not self.enabled:
            return
        from PySide6.QtCore import QTimer

        self.recorder.window = window
        window.data_manager.twin_event = self.recorder.event
        self._hook_gui_calibration(window)
        self.recorder.start()
        self._start_link(window)

        buttons = getattr(window.main_page, "twin_buttons", None)
        if buttons is not None:
            buttons.status_source = self.status_text
            buttons.refresh()

        # Ctrl+C / SIGTERM: stop every actuator and leave the event loop, so shutdown() saves everything.
        try:
            signal.signal(signal.SIGINT, self._on_signal)
            signal.signal(signal.SIGTERM, self._on_signal)
            self._tick = QTimer()
            self._tick.timeout.connect(lambda: None)   # lets Python run the signal handler while Qt is idle
            self._tick.start(200)
        except Exception as exc:
            print("[twin] signal handlers not installed: %s" % exc)

    def _hook_gui_calibration(self, window):
        try:
            from . import camera_measure
            if not camera_measure.ACTIVE:
                return
            worker = window.camera_controller.worker
            worker.calibration_finished.connect(
                lambda coef, px: camera_measure.save_gui_calibration(
                    coef, px, getattr(worker, "calibration_known_diameter", None)))
        except Exception as exc:
            print("[camera] GUI calibration hook not installed: %s" % exc)

    def _start_link(self, window):
        from . import link as link_module
        buttons = getattr(window.main_page, "twin_buttons", None)
        if not link_module.enabled():
            print("[twin_link] TWIN_LINK=0: no twin link, the two buttons stay disabled")
            return
        self.link = link_module.TwinLink(self.recorder).start()
        self.recorder.link = self.link
        self._start_video()
        if self.link is None or buttons is None:
            return
        from . import control, faults
        self.control = control.TwinControl(window, self.recorder, buttons.control_button)
        self.faults = faults.PhysicalFaults(window, self.recorder, self.control.hosts, buttons.fault_button)
        self.control.faults = self.faults
        self.control.watch_fault_button(buttons.fault_button)
        self.link.control = self.control
        self.link.faults = self.faults
        hosts = ", ".join(sorted(self.control.hosts))
        buttons.enable("When ON, the PC running the digital twin can change the setpoints (from: %s)" % hosts,
                       "When ON, the digital twin can inject faults into this machine (cleared above %.0f C)"
                       % faults.T_MAX)

    def _start_video(self):
        """Camera frames for the twin (frame_stream.py): the measuring camera when the camera model runs, and the
        overview webcam (webcam.py) when there is one."""
        if self.link is None:
            return
        try:
            from . import camera_measure, frame_stream
            if not frame_stream.enabled():
                return
            if camera_measure.ACTIVE:
                self.video = frame_stream.FrameStream(self.link, self.recorder.t0).start()
                camera_measure.stream = self.video
                self.link.cameras["microscope"] = self.video
        except Exception as exc:
            print("[frame_stream] microscope video not started: %s" % exc)
        try:
            from . import frame_stream, webcam
            self.webcam = webcam.start(self.link, self.recorder.t0, fake=self.fake)
        except Exception as exc:
            print("[webcam] not started: %s" % exc)

    def status_text(self):
        """Three short lines for the status label next to the two buttons."""
        twin = "twin: off" if self.link is None else "twin: %d connected" % len(self.link.clients)
        return "\n".join((twin, "fault: %s" % (self.recorder.fault or "none"),
                          "phase: %s" % (self.recorder.phase or "--")))

    def _on_signal(self, *_):
        print("\n[twin] closing: everything stops and is saved...")
        try:
            self.window.main_page.stop_all_controls()
            self.window.camera_controller.stop()
            self.window.serial_manager.stop()
        except Exception as exc:
            print("[twin] stop: %s" % exc)
        from PySide6.QtWidgets import QApplication
        # exit(), not quit(): quit() closes the window first, which would open the exit confirmation dialog.
        QApplication.instance().exit(0)

    # ---- after the event loop ----------------------------------------------------------------------------------
    def shutdown(self):
        if self._closed or not self.enabled:
            return
        self._closed = True
        if self._tick is not None:
            self._tick.stop()
        if self.faults is not None:
            try:
                self.faults.shutdown()
            except Exception as exc:
                print("[twin_faults] shutdown: %s" % exc)
        rec = self.recorder
        if rec.running:
            rec.event("gui_closed")
            time.sleep(2 * rec.period)
            rec.stop()
            if rec.thread is not None:
                rec.thread.join(timeout=3)
        if self.window is not None:
            self.window.data_manager.twin_event = None
        if self.video is not None:
            self.video.stop()
        if self.webcam is not None:
            self.webcam.stop()
        if self.link is not None:
            self.link.stop()
        if self.frames is not None:
            self.frames.stop()
        if self.ig is not None:
            self.ig.stop()
        print("[recorder] %d rows in %s" % (rec.rows, rec.path))
        print("[twin] everything saved in %s" % rec.out_dir)


def _report_ig(ig, timeout=6.0):
    """Background: says once whether the IG-028 is streaming (the GUI does not wait for it)."""
    t_end = time.time() + timeout
    while time.time() < t_end and ig.samples == 0:
        time.sleep(0.1)
    last = ig.latest()
    if last is not None:
        print("[ig_sensor] streaming: %.3f mm (%.1f mV) from %s" % (last[1], last[2], ig.port))
    else:
        print("[ig_sensor] NO DATA from %s yet (%s). The sensor reconnects by itself when the Teensy shows up."
              % (ig.port, ig.last_error or "port opened, nothing received"))
