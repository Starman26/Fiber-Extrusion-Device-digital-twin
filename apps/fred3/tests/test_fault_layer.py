"""Fault layer of the ESP32 firmware (PACKET_SET_FAULT), tried on the simulated ESP32 (python/twin/fake_hw.py).

    python tests/test_fault_layer.py     (from the GUI folder; no Qt, no hardware, about a minute)

Checks the packet layout against the firmware source, that the simulated ESP32 plays the faults where the firmware does
(after the PID limits, before the PIDs) while STATUS keeps the controller's commands, that a fault ends by itself, and
that the Pi-side filters stand aside when the ESP32 plays the fault. The real firmware is NOT run here: it still has to
be compiled and tried on the machine. Exit code 0 only when every check passed.
"""
import os
import re
import struct
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, ROOT)
os.environ.pop("FAKE_STOCK_FIRMWARE", None)
os.environ["FAKE_T0"] = "95"

from python.communication.protocol import PacketType, fault_payload  # noqa: E402
from python.twin import fake_hw  # noqa: E402

FAILED = []
FIRMWARE = os.path.join(ROOT, "firmware", "EduFrED_V3.0_ESP32_twin")


def check(name, ok, detail=""):
    print("%s  %s%s" % ("ok  " if ok else "FAIL", name, "" if ok else "   <- %s" % (detail,)))
    if not ok:
        FAILED.append(name)


class Link:
    """Talks to a FakeEsp32 like the serial manager: heartbeats, commands, the last STATUS."""

    def __init__(self):
        self.esp, self.seq, self.replies, self.status, self.buf = fake_hw.FakeEsp32(), 0, {}, {}, bytearray()

    def send(self, ptype, payload=b""):
        self.seq = (self.seq + 1) & 0xFF
        self.esp.feed(fake_hw.encode(ptype, self.seq, payload))
        return self.seq

    def pump(self):
        with self.esp.lock:
            self.buf += self.esp.out
            self.esp.out.clear()
        while True:
            i = self.buf.find(b"\xAA\x55")
            if i < 0 or len(self.buf) < i + 5 or len(self.buf) < i + 7 + self.buf[i + 4]:
                return
            n = self.buf[i + 4]
            ptype, seq, payload = self.buf[i + 2], self.buf[i + 3], bytes(self.buf[i + 5:i + 5 + n])
            del self.buf[:i + 7 + n]
            if ptype in (0x02, 0x03):
                self.replies[seq] = ptype
            elif ptype == 0x30:
                v = struct.unpack_from("<IIIIII", payload, 0)
                self.status = {"target_rpm": v[0] / 1000.0, "rpm": v[1] / 1000.0, "temperature": v[4] / 100.0,
                               "heat_duty": payload[24], "motor_duty": payload[25], "fan_duty": payload[26],
                               "fault_layer_active": bool(payload[27] & 0x20)}

    def run(self, seconds, collect=None):
        rows, end = [], time.time() + seconds
        while time.time() < end:
            self.send(PacketType.HEARTBEAT)
            time.sleep(0.1)
            self.pump()
            if collect:
                rows.append({k: self.status.get(k) for k in collect})
        return rows

    def reply(self, seq):
        self.run(0.2)
        return self.replies.get(seq)


def mean(rows, key):
    return sum(r[key] for r in rows) / max(len(rows), 1)


def pid(target, kp, ki, kd, scale):
    return struct.pack("<BIIII", 1, int(target * scale), int(kp * 1000), int(ki * 1000), int(kd * 1000))


def main():
    # ---- packet layout against the firmware source
    ino = open(os.path.join(FIRMWARE, "EduFrED_V3.0_ESP32_twin.ino"), encoding="utf-8").read()
    header = open(os.path.join(FIRMWARE, "protocol.h"), encoding="utf-8").read()
    payload = fault_payload(True, heater=0.3, motor=0.65, motor_offset=36, encoder_keep=0.8, encoder_glitch=0.02,
                            temp_offset=8.0, feed=0.5, fan=0.65, surge_period=60, surge_low=0.2, surge_high=1.4, max_s=120)
    check("fault packet is 22 bytes, as the firmware expects", len(payload) == 22 and "packet.length != 22" in ino)
    check("packet type 0x18 on both sides", PacketType.SET_FAULT == 0x18 and re.search(r"PACKET_SET_FAULT\s*=\s*0x18", header))
    offsets = {name: int(i) for name, i in re.findall(r"const uint(?:8|16)_t (\w+) = (?:readUInt16LE\(&)?packet\.payload\[(\d+)\]", ino)
               if name in ("heater", "motor", "motorOffset", "encoderKeep", "encoderGlitch", "tempOffset", "feed", "fan",
                           "surgePeriod", "surgeLow", "surgeHigh", "maxSeconds")}
    expected = {"heater": (1, "<H", 300), "motor": (3, "<H", 650), "motorOffset": (5, "<B", 36), "encoderKeep": (6, "<H", 800),
                "encoderGlitch": (8, "<B", 20), "tempOffset": (9, "<H", 80), "feed": (11, "<H", 500), "fan": (13, "<B", 65),
                "surgePeriod": (14, "<H", 60), "surgeLow": (16, "<H", 200), "surgeHigh": (18, "<H", 1400), "maxSeconds": (20, "<H", 120)}
    for name, (offset, fmt, value) in expected.items():
        check("field %s at byte %d" % (name, offset),
              offsets.get(name) == offset and struct.unpack_from(fmt, payload, offset)[0] == value, offsets.get(name))
    check("every FAULT LAYER output keeps reporting the command",
          "heatDuty = (uint8_t)output_Temp;" in ino and "motorDuty = (int)output_Motor;" in ino and "(1 << 5)" in ino)

    # ---- the simulated ESP32 in closed loop
    link = Link()
    link.send(PacketType.SET_TEMPERATURE_PID, pid(95.0, 1.0, 0.05, 0.3, 100))
    link.send(PacketType.SET_MOTOR_PID, pid(30.0, 3.0, 20.0, 0.0, 1000))   # quick gains: the toy plant is slow
    link.send(PacketType.SET_FAN, bytes([1, 255]))
    link.send(PacketType.SET_EXTRUDER, struct.pack("<BI", 1, 200))
    link.run(12.0)
    keys = ("rpm", "motor_duty", "temperature", "heat_duty", "fan_duty", "fault_layer_active")
    base = link.run(3.0, keys)
    check("nominal: spool on its set-point, no fault flag",
          abs(mean(base, "rpm") - 30.0) < 1.5 and not any(r["fault_layer_active"] for r in base), mean(base, "rpm"))

    bad = link.send(PacketType.SET_FAULT, fault_payload(True, temp_offset=25.0))
    check("out-of-range fault is rejected", link.reply(bad) == 0x03)
    check("and nothing changed", not link.status["fault_layer_active"])

    seq = link.send(PacketType.SET_FAULT, fault_payload(True, motor_offset=36, max_s=60))
    check("F1 spool load acknowledged", link.reply(seq) == 0x02)
    link.run(3.0)
    load = link.run(3.0, keys)
    check("F1: reported spool duty rises by about the load, speed held",
          30 < mean(load, "motor_duty") - mean(base, "motor_duty") < 42 and abs(mean(load, "rpm") - 30.0) < 1.5,
          (mean(base, "motor_duty"), mean(load, "motor_duty"), mean(load, "rpm")))
    check("fault flag set in STATUS", all(r["fault_layer_active"] for r in load))

    seq = link.send(PacketType.SET_FAULT, fault_payload(True, encoder_keep=0.8, max_s=60))
    link.run(4.0)
    enc = link.run(3.0, keys)
    true_rpm = fake_hw.PLANT.rpm
    check("F2: reported speed on the set-point while the spool really turns faster",
          abs(mean(enc, "rpm") - 30.0) < 1.5 and 35.0 < true_rpm < 40.0, (mean(enc, "rpm"), true_rpm))

    link.send(PacketType.SET_FAULT, fault_payload(False))
    before = link.run(2.0, keys)
    link.send(PacketType.SET_FAULT, fault_payload(True, temp_offset=8.0, max_s=60))
    link.run(1.0)
    bias = link.run(1.0, keys)
    check("F5: reported temperature jumps by the bias and the heater command falls",
          6.0 < mean(bias, "temperature") - mean(before, "temperature") < 10.0
          and mean(bias, "heat_duty") < mean(before, "heat_duty") - 3,
          (mean(before, "temperature"), mean(bias, "temperature"), mean(before, "heat_duty"), mean(bias, "heat_duty")))

    link.send(PacketType.SET_FAULT, fault_payload(True, fan=0.0, feed=0.5, max_s=60))
    link.run(0.5)
    check("F7/F10: fan and extruder commands still reported as asked",
          link.status["fan_duty"] == 255 and link.esp.extruder_rpm == 0.2 and abs(link.esp._feed_factor(time.time()) - 0.5) < 1e-9)

    link.send(PacketType.SET_FAULT, fault_payload(True, surge_period=6, surge_low=0.2, surge_high=1.4, max_s=60))
    factors = set()
    for _ in range(70):
        factors.add(round(link.esp._feed_factor(time.time()), 3))
        link.run(0.1)
    check("F6: the feed alternates between the low and the high factor", factors == {0.2, 1.4}, factors)

    link.send(PacketType.SET_FAULT, fault_payload(True, motor=0.65, max_s=1))
    link.run(2.5)
    check("a fault ends by itself after its maximum time", not link.status["fault_layer_active"] and not link.esp.fl_on)

    link.send(PacketType.SET_FAULT, fault_payload(True, motor=0.65, max_s=60))
    link.run(0.3)
    seq = link.send(PacketType.SET_FAULT, fault_payload(False))
    check("clear packet acknowledged and the fault is gone", link.reply(seq) == 0x02 and not link.esp.fl_on)
    link.send(PacketType.SET_FAULT, fault_payload(True, motor=0.65, max_s=60))
    link.send(PacketType.STOP_ALL)
    check("STOP_ALL clears the fault", not link.esp.fl_on)
    link.esp.running = False

    fake_hw.STOCK = True
    stock = Link()
    seq = stock.send(PacketType.SET_FAULT, fault_payload(False))
    check("stock firmware rejects the packet (the Pi then emulates the faults itself)", stock.reply(seq) == 0x03)
    stock.esp.running = False
    fake_hw.STOCK = False

    # ---- Pi-side filters stand aside when the ESP32 plays the fault (PySide6 is not needed for this part)
    if "PySide6" not in sys.modules:
        try:
            import PySide6.QtCore  # noqa: F401
        except ImportError:
            qt = types.ModuleType("PySide6.QtCore")
            qt.QObject, qt.Signal = object, lambda *a, **k: None
            sys.modules["PySide6"], sys.modules["PySide6.QtCore"] = types.ModuleType("PySide6"), qt
    from python.twin import faults
    check("every firmware fault is also a fault of the Pi list", set(faults.FIRMWARE) <= set(faults.EFFECTS))
    for kind, spec in faults.FIRMWARE.items():
        try:
            ok = len(fault_payload(True, max_s=120, **spec)) == 22
        except Exception as exc:
            ok = False
            print(exc)
        check("firmware fault %s builds a packet" % kind, ok)
        esp = fake_hw.FakeEsp32()
        check("and the firmware limits accept %s" % kind, esp._set_fault(fault_payload(True, max_s=120, **spec)))
        esp.running = False
    faults._current.update(kind="supply_sag", effect={}, firmware=dict(faults.FIRMWARE["supply_sag"]))
    gains = {"active": True, "target_temp": 95.0, "kp": 1.0, "ki": 0.05, "kd": 0.3}
    check("closed loop: gains and set-point go out untouched", faults.command_filter("set_temperature_pid", gains) == gains)
    check("open loop: the Pi still scales the duty", faults.command_filter("set_heater", {"active": True, "duty": 10})["duty"] == 4)
    st = {"temperature": 95.0, "target_temperature": 95.0, "rpm": 30.0, "target_rpm": 30.0, "heat_duty": 9, "motor_duty": 70,
          "fan_duty": 255, "temperature_control_active": True, "motor_control_active": True}
    check("closed loop: STATUS passes as the firmware sent it", faults.status_filter(dict(st)) == st)
    faults._current.update(kind="", effect={}, firmware=None)

    print("\n%s" % ("ALL OK" if not FAILED else "FAILED: %s" % ", ".join(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
