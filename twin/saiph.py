"""Rows of a FrED that sits on another bridge, read through your ORION account (the Saiph protocol).

    from twin.saiph import saiph_rows
    for kind, msg in saiph_rows("fred3-lab-1"):          # ("meta", {...}) and ("row", {...}), like shadow.tcp_rows
        ...
    python -m twin.saiph fred3-lab-1 [--rate-hz 10] [--fields temperature_C,diameter_camera_mm]   prints them
    device_action("fred3-lab-1", "set_setpoints", {"target_temperature_C": 100})   control, as the IP link does

How it works: POST /api/devices/{id}/rows asks ORION for the machine's live rows; the server tells the bridge
that holds the machine (plugin orion-bridge-fred3 0.4.0 or newer) to publish them, and relays them to this
reader on a WebSocket of their own. Every message is one JSON object in the shape of the twin link itself:
{"meta": {...}, "stamp": ...} once per session (and first, when joining a running stream), then
{"row": {...}} per sample, at the machine's 10 Hz or the rate asked for. Rows flow only while a reader is
connected; when it leaves, the bridge is told to stop.

Needs orion-bridge (for your session: `orion login`) and websockets. For tests, SAIPH_API_BASE and
SAIPH_TOKEN replace the server and the session.
"""
import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from twin.video import split_meta

__all__ = ["saiph_rows", "start_rows", "devices", "device_action", "ApiError", "main"]


def api_base():
    override = os.environ.get("SAIPH_API_BASE", "").strip().rstrip("/")
    if override:
        return override
    from orion_bridge.servers import get_server_url
    parts = urllib.parse.urlsplit(get_server_url("cloud"))
    return "%s://%s" % ({"wss": "https", "ws": "http"}[parts.scheme], parts.netloc)


def token():
    override = os.environ.get("SAIPH_TOKEN", "").strip()
    if override:
        return override
    from orion_bridge.credentials import get_access_token
    tok = get_access_token()
    if not tok:
        raise RuntimeError("No ORION session on this computer. Run:  orion login")
    return tok


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


def call(path, body=None, timeout=20.0):
    req = urllib.request.Request(
        api_base() + path, data=None if body is None else json.dumps(body).encode(),
        method="GET" if body is None else "POST",
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8")).get("detail")
        except Exception:  # noqa: BLE001
            detail = None
        if isinstance(detail, dict):
            raise ApiError(e.code, str(detail.get("error_code") or ""), str(detail.get("message") or detail)) from None
        raise ApiError(e.code, "", str(detail or e.reason)) from None


def devices(device_type="fred3"):
    """[(device_id, lab or bridge, connected)] of the devices of that type in your account."""
    out = []
    for r in call("/api/robots").get("robots") or []:
        card = r.get("capability_card") or {}
        if (r.get("type") or card.get("device_type")) == device_type:
            out.append((r.get("robot_id"), r.get("lab_id") or r.get("bridge_id") or "?", bool(r.get("connected", True))))
    return out


def device_action(device, action, params=None, timeout_s=30.0):
    """Runs one action of the device's bridge plugin through ORION (POST /api/devices/{id}/actions).

    Returns the action's data; raises ApiError when ORION or the machine refuses it.
    """
    body = {"action": action, "params": params or {}, "timeout_s": timeout_s, "client": {"name": "fred-twin"}}
    out = call("/api/devices/%s/actions" % urllib.parse.quote(device, safe=""), body, timeout=timeout_s + 10.0)
    result = out.get("result") if isinstance(out.get("result"), dict) else {}
    if result.get("status") == "error":
        raise ApiError(200, str(result.get("error_code") or ""), str(result.get("error") or "refused by the machine"))
    data = result.get("data")
    return data if isinstance(data, dict) else result


def start_rows(device, rate_hz=10.0):
    """Ask ORION for the live rows of a device: {stream_id, ws_url, rate_hz, max_seconds, ...}."""
    return call("/api/devices/%s/rows" % urllib.parse.quote(device, safe=""), {"rate_hz": rate_hz})


def saiph_rows(device, rate_hz=10.0, stop=None, warn=None, retry_s=3.0, idle_s=5.0):
    """Yields ("meta", msg), ("row", row) and ("frame", (meta, jpeg)) for the device, reconnecting until ``stop`` (a
    threading.Event) is set. Frames come while the machine's camera runs (fred3 plugin >= 0.5.0, twin/video.py).

    ``warn(text)`` gets one line per problem (no session, device not connected, stream closed); default: stderr.
    A stream ends when its time limit runs out, the machine disconnects, or the server is restarted: it is asked
    for again. The machine's session header comes first every time, so a twin can reset on a new ``stamp``.
    """
    stop = stop or threading.Event()
    warn = warn or (lambda text: print(text, file=sys.stderr, flush=True))
    try:
        from websockets.sync.client import connect
    except Exception as e:  # noqa: BLE001
        raise RuntimeError("the websockets package (>= 12) is needed: pip install websockets") from e
    while not stop.is_set():
        try:
            info = start_rows(device, rate_hz)
        except ApiError as e:
            if e.status in (404, 405) and "not connected" not in str(e).lower() and e.code == "":
                warn("the ORION server does not relay live rows yet (deploy the backend with /api/devices/{id}/rows)")
            elif e.status == 404:
                warn("device %r is not connected or not visible to your account" % device)
            else:
                warn("ORION refused the rows of %r: %s (%s)" % (device, e, e.code or e.status))
            stop.wait(retry_s)
            continue
        except Exception as e:  # noqa: BLE001
            warn("no connection with ORION: %s" % e)
            stop.wait(retry_s)
            continue
        opened = False
        try:
            with connect(info["ws_url"], open_timeout=10, max_size=1024 * 1024) as ws:
                ws.send(json.dumps({"token": token(), "stream_id": info["stream_id"]}))
                opened = True
                while not stop.is_set():
                    try:
                        text = ws.recv(timeout=idle_s)
                    except TimeoutError:
                        warn("no rows from %r for %.0f s" % (device, idle_s))
                        continue
                    if isinstance(text, (bytes, bytearray)):
                        meta, jpeg = split_meta(bytes(text))   # a camera frame (fred3 plugin >= 0.5.0)
                        if meta is not None:
                            yield "frame", (meta, jpeg)
                        continue
                    try:
                        msg = json.loads(text)
                    except ValueError:
                        continue
                    if not isinstance(msg, dict):
                        continue
                    if "meta" in msg:
                        yield "meta", msg
                    elif isinstance(msg.get("row"), dict):
                        yield "row", msg["row"]
        except Exception as e:  # noqa: BLE001 — the server closed (time limit, machine gone) or the network dropped
            if stop.is_set():
                break
            reason = getattr(getattr(e, "rcvd", None), "reason", "") or type(e).__name__
            warn(("rows stream of %r closed (%s); asking again" if opened else
                  "could not open the rows channel of %r (%s); retrying") % (device, reason))
            stop.wait(1.0 if opened else retry_s)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m twin.saiph", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("device", nargs="?", help="device id on ORION (default: the first fred3 of your account)")
    ap.add_argument("--rate-hz", type=float, default=10.0)
    ap.add_argument("--fields", default="t_s,temperature_C,spooler_rpm,diameter_camera_mm,phase,fault",
                    help="row fields to print, comma-separated; 'all' prints the whole row")
    ap.add_argument("--list", action="store_true", help="list the fred3 devices of your account and exit")
    args = ap.parse_args(argv)
    if args.list:
        for did, where, connected in devices():
            print("%-24s %-20s %s" % (did, where, "connected" if connected else "offline"))
        return 0
    device = args.device
    if not device:
        found = devices()
        if not found:
            print("your account has no fred3 device right now", file=sys.stderr)
            return 1
        device = found[0][0]
    fields = None if args.fields == "all" else [f for f in args.fields.split(",") if f]
    stop = threading.Event()
    n, t0 = 0, time.monotonic()
    try:
        for kind, msg in saiph_rows(device, args.rate_hz, stop=stop):
            if kind == "meta":
                print("session %s  machine %s" % (msg.get("stamp"), (msg.get("meta") or {}).get("twin_machine")))
                continue
            n += 1
            shown = msg if fields is None else {k: msg.get(k) for k in fields}
            print(json.dumps(shown, default=str), "  (%.1f rows/s)" % (n / max(0.001, time.monotonic() - t0)))
    except KeyboardInterrupt:
        stop.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
