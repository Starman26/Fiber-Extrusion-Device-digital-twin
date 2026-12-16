"""Simulated FrED 3.0 hardware to try the GUI, the recorder and the twin link on any PC:
    python main.py --fake      (or FRED3_FAKE=1 python main.py)

  FakeSerial   an ESP32 speaking the real protocol (AA 55 packets, CRC-16, ACK/NACK, STATUS every 100 ms, 500 ms
               heartbeat watchdog) with the firmware loops (temperature PID 0.2 s 0-15 PWM, spooler PID 10 ms, diameter
               PID 2 s) on a toy plant. It reports the PID outputs (the firmware fix); FAKE_STOCK_FIRMWARE=1 reports
               them like the stock firmware (open-loop value only).
  FakeCapture  640x480 frames with a bright fiber band whose width follows the toy plant (no fiber without feed,
               spooler and T > 80 C)
  FakeIG       IG-028 replacement with the same interface as ig_sensor.IGSensor (FAKE_IG=0 to run without it)
The plant is a toy, not the twin: it only has to move in the right direction.
"""
import math
import os
import random
import struct
import threading
import time

import numpy as np

STOCK = os.environ.get("FAKE_STOCK_FIRMWARE") == "1"
NO_FAULT = {"heater": 1.0, "motor": 1.0, "motor_offset": 0.0, "encoder_keep": 1.0, "encoder_glitch": 0.0, "temp_offset": 0.0,
            "feed": 1.0, "fan": 1.0, "surge_period": 0.0, "surge_low": 1.0, "surge_high": 1.0}


def crc16(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def encode(ptype, seq, payload=b""):
    body = bytes([ptype, seq & 0xFF, len(payload)]) + bytes(payload)
    c = crc16(body)
    return b"\xAA\x55" + body + bytes([c & 0xFF, c >> 8])


class Plant:
    """Toy machine shared by the fake ESP32, camera and IG."""

    def __init__(self):
        self.T = float(os.environ.get("FAKE_T0", "22"))
        self.rpm = 0.0
        self.d = 0.0
        self.lock = threading.Lock()

    def step(self, dt, heat_duty, motor_duty, fan_duty, feed_rpm):
        with self.lock:
            self.T += dt * (40.0 * heat_duty / 255.0 - 0.02 * (self.T - 22.0))
            rpm_ss = max(0.0, 0.47 * motor_duty * 100.0 / 255.0 + (13.2 if motor_duty > 20 else 0.0))
            self.rpm += min(dt / 0.4, 1.0) * (rpm_ss - self.rpm)
            if feed_rpm > 0.01 and self.rpm > 3 and self.T > 80:
                target = 3.0 * math.sqrt(feed_rpm / self.rpm) * (1.0 - 0.12 * fan_duty / 255.0)
            else:
                target = 0.0
            self.d += min(dt / 5.0, 1.0) * (target - self.d)


PLANT = Plant()


class FakeEsp32:
    def __init__(self):
        self.out = bytearray()
        self.lock = threading.Lock()
        self.buf = bytearray()
        self.last_rx = None
        self.fault = False
        self.extruder_active, self.extruder_rpm = False, 0.0
        self.fan_duty, self.fan_active = 255, False
        self.heat_duty, self.motor_duty = 0, 0
        self.temp_on, self.motor_on, self.diam_on = False, False, False
        self.target_temp, self.kt = 120.0, (1.0, 0.05, 0.3)
        self.target_rpm, self.km = 30.0, (1.5, 0.8, 0.0)
        self.target_d, self.kdia = 0.9, (30.0, 0.0, 10.0)
        self.diameter = 0.0
        self.i_t = self.i_m = self.i_d = 0.0
        self.T_f = 22.0
        self.prev_T = 22.0
        self.prev_rpm = 0.0
        self.prev_d = 0.0
        self.heat_out, self.motor_out = 0, 0
        self.fl, self.fl_on, self.fl_t0, self.fl_max = dict(NO_FAULT), False, 0.0, 0.0   # the firmware's fault layer
        self.heat_carry = 0.0
        self.seq = 0
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _send(self, ptype, seq, payload=b""):
        with self.lock:
            self.out += encode(ptype, seq, payload)

    def feed(self, data):
        self.buf += data
        while True:
            i = self.buf.find(b"\xAA\x55")
            if i < 0:
                self.buf = self.buf[-1:]
                return
            if len(self.buf) < i + 5:
                return
            n = self.buf[i + 4]
            if len(self.buf) < i + 7 + n:
                return
            body = bytes(self.buf[i + 2:i + 5 + n])
            c = self.buf[i + 5 + n] | (self.buf[i + 6 + n] << 8)
            del self.buf[:i + 7 + n]
            if crc16(body) == c:
                self._handle(body[0], body[1], body[3:])

    def _handle(self, t, seq, p):
        self.last_rx, self.fault = time.time(), False
        u32 = lambda o: struct.unpack_from("<I", p, o)[0]
        if t == 0x01:
            pass
        elif t == 0x20:
            self._safe()
        elif t == 0x11 and len(p) == 2:
            self.fan_active, self.fan_duty = bool(p[0]), p[1]
        elif t == 0x10 and len(p) == 5:
            self.extruder_active, self.extruder_rpm = bool(p[0]), u32(1) / 1000.0
        elif t == 0x14 and len(p) == 2:
            self.motor_duty = p[1] if p[0] else 0
            self.motor_out = self.motor_duty
        elif t == 0x12 and len(p) == 2:
            self.heat_duty = p[1] if p[0] else 0
            self.heat_out = self.heat_duty
        elif t == 0x13 and len(p) == 17:
            self.target_temp, self.kt = u32(1) / 100.0, (u32(5) / 1000.0, u32(9) / 1000.0, u32(13) / 1000.0)
            self.temp_on = bool(p[0])
            if not self.temp_on:
                self.i_t, self.heat_out = 0.0, 0
        elif t == 0x15 and len(p) == 17:
            if not self.diam_on:
                self.target_rpm = u32(1) / 1000.0
            self.km = (u32(5) / 1000.0, u32(9) / 1000.0, u32(13) / 1000.0)
            self.motor_on = bool(p[0])
            if not self.motor_on:
                self.motor_out = 0
        elif t == 0x16 and len(p) == 17:
            self.target_d, self.kdia = u32(1) / 10000.0, (u32(5) / 1000.0, u32(9) / 1000.0, u32(13) / 1000.0)
            self.diam_on = bool(p[0])
            if not self.diam_on:
                self.i_d = 0.0
        elif t == 0x17 and len(p) == 4:
            self.diameter = u32(0) / 10000.0
        elif t == 0x18 and not STOCK:
            if not self._set_fault(p):
                self._send(0x03, seq, bytes([t, 2]))
                return
        else:
            self._send(0x03, seq, bytes([t, 1]))
            return
        self._send(0x02, seq, bytes([t]))

    def _set_fault(self, p):
        """PACKET_SET_FAULT, same layout and limits as the firmware's handleSetFault."""
        if len(p) != 22:
            return False
        if p[0] == 0:
            self.fl, self.fl_on = dict(NO_FAULT), False
            return True
        (heater, motor, offset, keep, glitch, temp, feed, fan, period, low, high, max_s) = struct.unpack_from("<HHBHBHHBHHHH", p, 1)
        if (heater > 1000 or motor > 1000 or not 500 <= keep <= 1000 or glitch > 250 or temp > 200 or feed > 1000 or fan > 100
                or (period and not 6 <= period <= 600) or low > 1000 or not 1000 <= high <= 2000 or not 1 <= max_s <= 600):
            return False
        self.fl = {"heater": heater / 1000.0, "motor": motor / 1000.0, "motor_offset": float(offset), "encoder_keep": keep / 1000.0,
                   "encoder_glitch": glitch / 1000.0, "temp_offset": temp / 10.0, "feed": feed / 1000.0, "fan": fan / 100.0,
                   "surge_period": float(period), "surge_low": low / 1000.0, "surge_high": high / 1000.0}
        self.fl_t0, self.fl_max, self.fl_on = time.time(), float(max_s), True
        return True

    def _feed_factor(self, now):
        fl = self.fl
        k = fl["feed"]
        if fl["surge_period"] > 0:
            k *= fl["surge_low"] if (now - self.fl_t0) % fl["surge_period"] < fl["surge_period"] / 3.0 else fl["surge_high"]
        return k

    def _rpm_read(self):
        """What the firmware computes from the encoder: counts dropped, some samples corrupted."""
        rpm = PLANT.rpm * self.fl["encoder_keep"]
        if self.fl["encoder_glitch"] and random.random() < self.fl["encoder_glitch"]:
            rpm *= 1.5 + 2.5 * random.random()
        return rpm

    def _safe(self):
        self.fl, self.fl_on = dict(NO_FAULT), False
        self.extruder_active = False
        self.fan_duty = self.heat_duty = self.motor_duty = 0
        self.heat_out = self.motor_out = 0
        self.temp_on = self.motor_on = self.diam_on = False

    def _run(self):
        t_last = time.time()
        k = 0
        while self.running:
            time.sleep(0.01)
            now = time.time()
            dt, t_last = now - t_last, now
            k += 1
            if self.last_rx is not None and now - self.last_rx > 0.5 and not self.fault:
                self.fault = True
                self._safe()
            if self.fl_on and (now - self.fl_t0 > self.fl_max or PLANT.T > 160.0):
                self.fl, self.fl_on = dict(NO_FAULT), False
            fl = self.fl
            self.rpm_read = rpm = self._rpm_read()
            if self.motor_on:
                e = self.target_rpm - rpm
                self.i_m += e * 0.01
                d = (rpm - self.prev_rpm) / 0.01
                kp, ki, kd = self.km
                self.motor_out = int(min(255, max(0, kp * e + ki * self.i_m - kd * d)))
            else:
                self.i_m = 0.0
            self.prev_rpm = rpm
            if k % 20 == 0:
                T = PLANT.T + random.gauss(0, 0.3) + fl["temp_offset"]
                self.T_f += 0.3 * (T - self.T_f)
                if self.temp_on:
                    if self.T_f >= self.target_temp + 10:
                        out = 0.0
                    else:
                        e = self.target_temp - self.T_f
                        self.i_t = min(50.0, max(-50.0, self.i_t + e * 0.2))
                        kp, ki, kd = self.kt
                        out = kp * e + ki * self.i_t - kd * (self.T_f - self.prev_T) / 0.2
                    self.heat_out = int(min(15, max(0, out)))
                else:
                    self.i_t = 0.0
                self.prev_T = self.T_f
            if k % 200 == 0 and self.diam_on:
                e = self.target_d - self.diameter
                self.i_d += e * 2.0
                kp, ki, kd = self.kdia
                corr = kp * e + ki * self.i_d - kd * (self.diameter - self.prev_d) / 2.0
                self.prev_d = self.diameter
                self.target_rpm = min(60.0, max(1.0, 30.0 + corr))
            fan = (self.fan_duty if self.fan_active else 0) * fl["fan"]
            # the fault layer acts after the limits, in closed loop only; the reported outputs stay the commands
            heat = self.heat_out * fl["heater"] if self.temp_on else self.heat_out
            motor = max(0.0, self.motor_out * fl["motor"] - fl["motor_offset"]) if self.motor_on else self.motor_out
            feed = (self.extruder_rpm if self.extruder_active else 0.0) * self._feed_factor(now)
            PLANT.step(dt, heat, motor, fan, feed)
            if k % 10 == 0 and self.last_rx is not None and not self.fault:
                self._status()

    def _status(self):
        T = PLANT.T + random.gauss(0, 0.5) + self.fl["temp_offset"]
        sc = lambda v, s: int(round(v * s)) if v > 0 else 0
        payload = struct.pack("<IIIIII", sc(self.target_rpm, 1000), sc(getattr(self, "rpm_read", PLANT.rpm) + random.gauss(0, 0.3), 1000),
                              sc(self.diameter, 10000), sc(self.target_d, 10000), sc(T, 100), sc(self.target_temp, 100))
        heat = self.heat_duty if STOCK else self.heat_out
        motor = self.motor_duty if STOCK else self.motor_out
        flags = (self.extruder_active << 0) | (self.temp_on << 1) | (self.motor_on << 2) | (self.diam_on << 3) | (self.fault << 4) | (self.fl_on << 5)
        payload += bytes([heat & 0xFF, motor & 0xFF, self.fan_duty & 0xFF, flags])
        self.seq = (self.seq + 1) & 0xFF
        self._send(0x30, self.seq, payload)


class FakeSerial:
    """The pyserial calls SerialManager uses."""
    device = None

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout", 0.05) or 0.05
        self.is_open = True
        if FakeSerial.device is None:
            FakeSerial.device = FakeEsp32()
        self.dev = FakeSerial.device

    @property
    def in_waiting(self):
        return len(self.dev.out)

    def read(self, n=1):
        t_end = time.time() + self.timeout
        while not self.dev.out and time.time() < t_end:
            time.sleep(0.002)
        with self.dev.lock:
            chunk = bytes(self.dev.out[:max(1, n)])
            del self.dev.out[:len(chunk)]
        return chunk

    def write(self, data):
        self.dev.feed(bytes(data))
        return len(data)

    def flush(self):
        pass

    def reset_input_buffer(self):
        with self.dev.lock:
            self.dev.out.clear()

    def close(self):
        self.is_open = False


class FakeCapture:
    def __init__(self, *args, **kwargs):
        self.t0 = time.time()

    def isOpened(self):
        return True

    def set(self, *args):
        return True

    def release(self):
        pass

    def read(self):
        time.sleep(1 / 30.0)
        img = np.full((480, 640, 3), 25, np.uint8)
        d = PLANT.d
        if d > 0.02:
            w = d / 0.0085 * (1 + random.gauss(0, 0.03))
            yy, xx = np.mgrid[0:480, 0:640]
            cx = 320 + 0.15 * (yy - 240) + 3 * math.sin(time.time())
            band = np.abs(xx - cx) < w / 2.0
            img[band] = 220
        img = np.clip(img.astype(np.int16) + np.random.randint(-6, 7, img.shape), 0, 255).astype(np.uint8)
        return True, img


class FakeIG:
    """Same interface as ig_sensor.IGSensor, reading the toy plant diameter."""

    def __init__(self, stamp, out_dir):
        self.port, self.calib_path, self.calib = "fake", "fake", None
        self.stream_path = os.path.join(out_dir, "ig_stream_%s.csv" % stamp)
        self.connected, self.samples, self.last_error = False, 0, ""
        self.buf = []
        self.lock = threading.Lock()
        self.running = False

    def start(self):
        self.running, self.connected = True, True
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def _run(self):
        with open(self.stream_path, "w", encoding="utf-8") as fh:
            fh.write("t_epoch,t_ms,mv,raw,mm\n")
            t0 = time.time()
            while self.running:
                t = time.time()
                mm = PLANT.d + random.gauss(0, 0.004)
                with self.lock:
                    self.buf.append((t, mm, mm * 180.0))
                    self.buf = self.buf[-6000:]
                self.samples += 1
                fh.write("%.3f,%d,%.2f,0,%.4f\n" % (t, int((t - t0) * 1000), mm * 180.0, mm))
                time.sleep(0.01)

    def latest(self):
        with self.lock:
            return self.buf[-1] if self.buf else None

    def mean_between(self, t0, t1):
        with self.lock:
            v = [s[1] for s in self.buf if t0 <= s[0] <= t1]
        return (sum(v) / len(v), len(v)) if v else (float("nan"), 0)

    def stop(self):
        self.running = False


def install():
    """Replace the GUI's hardware access (serial port, USB detection, camera) before FrEDWindow is created.
    Only called in fake mode; nothing here is imported in a normal run."""
    import cv2
    import python.communication.serial_manager as sm
    import python.hardware.camera_detector as cd
    import python.hardware.esp32_detector as ed
    sm.serial.Serial = FakeSerial
    sm.SerialManager.find_esp32_port = lambda self: "FAKE-ESP32"
    ed.ESP32Detector.is_connected = classmethod(lambda cls: True)
    cd.CameraDetector.is_connected = classmethod(lambda cls: True)
    cd.CameraDetector.find_video_device = classmethod(lambda cls: "/dev/fake-video")
    cv2.VideoCapture = FakeCapture
    print("[fake_hw] simulated ESP32 (%s firmware), camera and IG" % ("stock" if STOCK else "fixed"))
