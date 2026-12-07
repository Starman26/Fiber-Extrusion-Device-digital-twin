"""Mini dashboard: upload a saved camera frame, see how fiber_width measures it and compare with the IG-028.

    python inspect_frame.py            (opens http://localhost:8765 in the browser; Ctrl+C to stop)
    python inspect_frame.py --port 9000 --results results

Upload a *_raw.png or *_binary.png from results/.../frames_<stamp>/. The page shows:
  - the frame with the measurement drawn on it: fiber band (green), axis (yellow), the width slices (cyan), the median
    slice (magenta) and the Hough lines of the original method (red)
  - camera: calibrated width (mm, px), angle, sharpness, valid or why rejected; original method for comparison
  - IG-028 at the capture time and LAG seconds later (the IG sees the same fiber later), and camera - IG
The capture time comes from the file name (<frame_id>_<epoch_ms>_...png); the IG from the ig_stream_*.csv under --results
that covers that time. Needs: pip install opencv-python numpy pyyaml
"""
import argparse
import base64
import bisect
import csv
import glob
import html
import json
import os
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import cv2
    import numpy as np
    import yaml  # noqa: F401  (calibration.yaml)
except ImportError as exc:
    sys.exit("missing package (%s): pip install opencv-python numpy pyyaml" % exc)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))   # apps/fred3: python/twin holds the camera model
from python.twin import fiber_width as fw  # noqa: E402
IG_HALF_WINDOW_S = 0.3
NAME_RE = re.compile(r"(\d+)_(\d{12,14})_(raw|binary)\.png$", re.I)


# ---- data lookups --------------------------------------------------------------------------------------------------
class Data:
    def __init__(self, results_dir):
        self.results = results_dir
        self.lock = threading.Lock()
        self.streams = []        # (t_first, t_last, path)
        self.loaded = {}         # path -> (t array, mm array, cumsum)
        self.frames = {}         # png name -> (index row dict, frames dir)
        for path in glob.glob(os.path.join(results_dir, "**", "ig_stream_*.csv"), recursive=True):
            span = self._span(path)
            if span:
                self.streams.append((span[0], span[1], path))
        for path in glob.glob(os.path.join(results_dir, "**", "frames_*.csv"), recursive=True):
            folder = os.path.join(os.path.dirname(path), os.path.basename(path)[:-4])
            try:
                with open(path, encoding="utf-8") as fh:
                    for row in csv.DictReader(fh):
                        self.frames[row["raw_png"]] = (row, folder)
                        self.frames[row["binary_png"]] = (row, folder)
            except Exception:
                pass
        print("IG streams: %d   indexed frames: %d   (under %s)" % (len(self.streams), len(self.frames) // 2, results_dir))

    @staticmethod
    def _span(path):
        try:
            with open(path, "rb") as fh:
                fh.readline()
                first = float(fh.readline().split(b",")[0])
                fh.seek(0, os.SEEK_END)
                fh.seek(max(0, fh.tell() - 4096))
                last = float([l for l in fh.read().splitlines() if l.strip()][-1].split(b",")[0])
            return first, last
        except Exception:
            return None

    def _stream(self, t):
        for t0, t1, path in self.streams:
            if t0 - 30 <= t <= t1 + 30:
                with self.lock:
                    if path not in self.loaded:
                        ts, mm = [], []
                        with open(path, encoding="utf-8") as fh:
                            for row in csv.DictReader(fh):
                                try:
                                    v = float(row["mm"])
                                except (TypeError, ValueError):
                                    continue
                                if v == v:
                                    ts.append(float(row["t_epoch"]))
                                    mm.append(v)
                        order = np.argsort(ts)
                        ta, ma = np.asarray(ts)[order], np.asarray(mm)[order]
                        self.loaded[path] = (ta, ma, np.r_[0.0, np.cumsum(ma)])
                    return path, self.loaded[path]
        return None, None

    def ig_mean(self, t):
        path, s = self._stream(t)
        if s is None:
            return None, 0, None
        ta, _, cum = s
        i0 = bisect.bisect_left(ta, t - IG_HALF_WINDOW_S)
        i1 = bisect.bisect_right(ta, t + IG_HALF_WINDOW_S)
        n = i1 - i0
        return ((cum[i1] - cum[i0]) / n if n else None), n, os.path.basename(path)


# ---- measurement ---------------------------------------------------------------------------------------------------
def legacy_px(binary):
    """Original fiber_camera.py method: Canny + HoughLinesP + x spread of the line end points."""
    edges = cv2.Canny(binary, 100, 250, apertureSize=3)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 30, minLineLength=30, maxLineGap=100)
    if lines is None or len(lines) <= 1:
        return 0.0, lines
    lm, lM, rm, rM = 1e9, 0, 1e9, 0
    for x0, _, x1, _ in np.asarray(lines).reshape(-1, 4):
        lm = min(lm, x0, x1); lM = max(lM, min(x0, x1)); rm = min(rm, max(x0, x1)); rM = max(rM, x0, x1)
    return ((lM - lm) + (rM - rm)) / 2.0, lines


def overlay(base_bgr, m, lines):
    img = base_bgr.copy()
    if "component" in m:
        contours, _ = cv2.findContours(m["component"].astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(img, contours, -1, (80, 220, 80), 1)
    if lines is not None:
        for x0, y0, x1, y1 in np.asarray(lines).reshape(-1, 4):
            cv2.line(img, (int(x0), int(y0)), (int(x1), int(y1)), (60, 60, 255), 1)
    if "axis" in m:
        x0, y0, vx, vy = m["axis"]
        L = 1000
        cv2.line(img, (int(x0 - L * vx), int(y0 - L * vy)), (int(x0 + L * vx), int(y0 + L * vy)), (0, 220, 255), 1)

        def pt(s, t):
            return int(round(x0 + s * vx - t * vy)), int(round(y0 + s * vy + t * vx))
        slices = m.get("slices", [])
        for i, (s, t0, t1) in enumerate(slices):
            if i % 3 == 0:
                cv2.line(img, pt(s, t0), pt(s, t1), (255, 220, 0), 1)
        if slices:
            widths = [t1 - t0 + 1 for _, t0, t1 in slices]
            k = int(np.argmin(np.abs(np.asarray(widths) - m["width_px"])))
            s, t0, t1 = slices[k]
            cv2.line(img, pt(s, t0 - 6), pt(s, t1 + 6), (255, 0, 255), 2)
    big = cv2.resize(img, (img.shape[1] * 2, img.shape[0] * 2), interpolation=cv2.INTER_NEAREST)
    ok, png = cv2.imencode(".png", big)
    return base64.b64encode(png.tobytes()).decode("ascii")


def analyse(data, name, payload, lag):
    img = cv2.imdecode(np.frombuffer(payload, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("not an image")
    info = data.frames.get(os.path.basename(name))
    row, folder = info if info else (None, None)
    is_binary = "_binary" in name.lower() or img.ndim == 2 or (img.ndim == 3 and img.shape[2] == 1)

    raw_bgr = None
    if is_binary:
        binary = img if img.ndim == 2 else img[:, :, 0]
        if row is not None:   # the raw twin gives the gray image (sharpness) and a nicer picture
            raw_bgr = cv2.imread(os.path.join(folder, row["raw_png"]))
        gray = cv2.cvtColor(fw.crop_rows(raw_bgr), cv2.COLOR_BGR2GRAY) if raw_bgr is not None else None
        base = fw.crop_rows(raw_bgr) if raw_bgr is not None else cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)
        source = "binary" + (" + raw from disk" if raw_bgr is not None else "")
    else:
        raw_bgr = img[:, :, :3] if img.shape[2] == 4 else img
        rgb = cv2.cvtColor(fw.crop_rows(raw_bgr), cv2.COLOR_BGR2RGB)
        gray, binary = fw.preprocess(rgb)
        base = fw.crop_rows(raw_bgr)
        source = "raw (filters: erode, dilate, gaussian, threshold 100)"

    m = fw.measure(binary, gray, details=True)
    cal = fw.load_calibration()
    usable = cal is not None and cal.accepts(m)
    cam_mm = cal.to_mm(m["width_px"]) if (cal is not None and np.isfinite(m["width_px"])) else None
    leg_px, lines = legacy_px(binary)
    try:
        coef = float(yaml.safe_load(open(fw.paths.calibration_to_read(), encoding="utf-8")).get("diameter_coefficient", 0))
    except Exception:
        coef = 0.0

    t = None
    hit = NAME_RE.search(name)
    if hit:
        t = int(hit.group(2)) / 1000.0
    elif row is not None:
        t = float(row["t_epoch"])
    ig_now = ig_lag = None
    ig_file = None
    n_now = n_lag = 0
    if t is not None:
        ig_now, n_now, ig_file = data.ig_mean(t)
        ig_lag, n_lag, _ = data.ig_mean(t + lag)

    def f(v, n=4):
        return None if v is None or not np.isfinite(v) else round(float(v), n)

    reason = m["reason"] or ("" if usable else ("out of focus" if cal else "no calibration"))
    return {
        "name": os.path.basename(name), "source": source, "t_epoch": t, "lag_s": lag,
        "valid": bool(usable), "reason": reason,
        "width_px": f(m["width_px"], 2), "camera_mm": f(cam_mm), "angle_deg": f(m["angle_deg"], 2),
        "center_x": f(m["center_x"], 1), "spread": f(m["spread"], 3), "sharpness": f(m["sharpness"], 3),
        "min_sharpness": f(cal.min_sharpness, 3) if cal else None, "calibration": repr(cal) if cal else "none",
        "legacy_px": f(leg_px, 1), "legacy_mm": f(leg_px * coef) if coef > 0 else None,
        "ig_now_mm": f(ig_now), "ig_now_n": n_now, "ig_lag_mm": f(ig_lag), "ig_lag_n": n_lag, "ig_file": ig_file,
        "error_mm": f(cam_mm - ig_lag) if (cam_mm is not None and ig_lag is not None) else None,
        "legacy_error_mm": f(leg_px * coef - ig_lag) if (coef > 0 and ig_lag is not None) else None,
        "live": {k: row.get(k) for k in ("diameter_mm", "diameter_raw_mm", "diameter_legacy_mm", "ig_mm_mean_window")
                 if row and row.get(k) not in (None, "")} if row else {},
        "image": overlay(base, m, lines),
    }


def default_lag():
    cal = fw.load_calibration()
    hit = re.search(r"lag ([+-]?\d+(?:\.\d+)?) s", cal.source) if cal else None
    return float(hit.group(1)) if hit else 2.0


# ---- web -----------------------------------------------------------------------------------------------------------
PAGE = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fiber Frame Inspector</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--mute:#667085;--line:#e3e6eb;--ok:#13804b;--bad:#c4321f;--acc:#2f5bd3}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--card:#1c2027;--ink:#e7eaf0;--mute:#9aa3b2;--line:#2c323c;--ok:#3ec27d;--bad:#ff6b57;--acc:#7c9cff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:20px 16px}h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mute);margin:0 0 16px}
.drop{border:2px dashed var(--line);border-radius:12px;padding:22px;text-align:center;background:var(--card);cursor:pointer}
.drop.over{border-color:var(--acc)}.row{display:flex;gap:16px;flex-wrap:wrap;margin-top:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}
.img{flex:1 1 560px;min-width:0}.img img{width:100%;height:auto;border-radius:8px;image-rendering:pixelated}
.side{flex:1 1 300px;display:flex;flex-direction:column;gap:12px}
.big{display:flex;gap:10px}.big div{flex:1;border:1px solid var(--line);border-radius:10px;padding:10px}
.big b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.big span{color:var(--mute);font-size:12px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td{padding:4px 0;border-bottom:1px solid var(--line)}
td:last-child{text-align:right}.ok{color:var(--ok)}.bad{color:var(--bad)}.mute{color:var(--mute);font-size:12px}
.legend span{display:inline-block;margin-right:12px}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:middle}
label{color:var(--mute)}input[type=number]{width:70px;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:3px 6px}
#hist td,#hist th{padding:4px 6px;font-size:12px}#hist th{color:var(--mute);text-align:right;font-weight:500}#hist th:first-child,#hist td:first-child{text-align:left}
#hist tr{cursor:pointer}.wrap{overflow-x:auto}
</style></head><body><main>
<h1>Fiber Frame Inspector</h1>
<p class="sub">Sube un <code>*_raw.png</code> o <code>*_binary.png</code> de <code>results/frames_&lt;stamp&gt;/</code>. Se mide con <code>fiber_width.py</code> (el mismo código del FrED) y se compara con el IG-028.</p>
<div class="drop" id="drop">Arrastra imágenes aquí o haz clic para elegir<input id="file" type="file" accept="image/png" multiple hidden></div>
<p style="margin:10px 0 0"><label>Retraso IG (s): <input id="lag" type="number" step="0.5" value="__LAG__"></label>
<span class="mute"> &nbsp;el IG ve la misma fibra este tiempo después que la cámara · calibración: __CAL__</span></p>
<div id="out"></div>
<div class="card" style="margin-top:16px"><b>Historial</b> <span class="mute">(clic en una fila para volver a verla)</span>
<div class="wrap"><table id="hist"><thead><tr><th>imagen</th><th>cámara mm</th><th>IG mm</th><th>error</th><th>método viejo</th><th>ángulo</th><th>nitidez</th><th>estado</th></tr></thead><tbody></tbody></table></div></div>
</main><script>
const drop=document.getElementById('drop'),file=document.getElementById('file'),out=document.getElementById('out'),hist=document.querySelector('#hist tbody');
const results=[];const n=(v,d=3)=>v==null?'—':Number(v).toFixed(d);const sg=(v,d=3)=>v==null?'—':(v>0?'+':'')+Number(v).toFixed(d);
drop.onclick=()=>file.click();file.onchange=()=>send([...file.files]);
['dragover','dragenter'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add('over')}));
['dragleave','drop'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.remove('over')}));
drop.addEventListener('drop',ev=>send([...ev.dataTransfer.files]));
async function send(files){for(const f of files){out.innerHTML='<p class="mute">Midiendo '+f.name+'…</p>';
 const r=await fetch('/measure?lag='+encodeURIComponent(document.getElementById('lag').value)+'&name='+encodeURIComponent(f.name),{method:'POST',body:await f.arrayBuffer()});
 const j=await r.json();if(j.error){out.innerHTML='<p class="bad">'+j.error+'</p>';continue}results.push(j);show(j);addRow(j,results.length-1)}}
function show(j){const st=j.valid?'<span class="ok">válida</span>':'<span class="bad">rechazada: '+j.reason+'</span>';
 const live=Object.keys(j.live).length?Object.entries(j.live).map(([k,v])=>`<tr><td>${k}</td><td>${n(+v,4)}</td></tr>`).join(''):'<tr><td class="mute" colspan=2>imagen no encontrada en un índice frames_*.csv</td></tr>';
 out.innerHTML=`<div class="row"><div class="card img"><img src="data:image/png;base64,${j.image}" alt="frame">
 <div class="legend mute" style="margin-top:6px"><span><i class="sw" style="background:#50dc50"></i>fibra</span><span><i class="sw" style="background:#ffdc00"></i>eje</span><span><i class="sw" style="background:#00dcff"></i>cortes de ancho</span><span><i class="sw" style="background:#ff00ff"></i>corte mediano</span><span><i class="sw" style="background:#ff3c3c"></i>líneas Hough (método viejo)</span></div>
 <div class="mute">${j.name} · ${j.source}</div></div>
 <div class="side"><div class="card"><div class="big"><div><span>Cámara</span><b>${n(j.camera_mm)}</b><span>mm</span></div><div><span>IG (+${j.lag_s} s)</span><b>${n(j.ig_lag_mm)}</b><span>mm</span></div><div><span>Error</span><b class="${j.error_mm!=null&&Math.abs(j.error_mm)<0.03?'ok':'bad'}">${sg(j.error_mm)}</b><span>mm</span></div></div>
 <p style="margin:8px 0 0">${st}</p></div>
 <div class="card"><table>
 <tr><td>Ancho perpendicular</td><td>${n(j.width_px,2)} px</td></tr><tr><td>Ángulo de la fibra</td><td>${n(j.angle_deg,1)}°</td></tr>
 <tr><td>Centro x</td><td>${n(j.center_x,0)} px</td></tr><tr><td>Uniformidad (spread)</td><td>${n(j.spread,3)}</td></tr>
 <tr><td>Nitidez (mín ${n(j.min_sharpness,3)})</td><td>${n(j.sharpness,3)}</td></tr>
 <tr><td>IG en la captura</td><td>${n(j.ig_now_mm)} mm (${j.ig_now_n})</td></tr><tr><td>IG +${j.lag_s} s</td><td>${n(j.ig_lag_mm)} mm (${j.ig_lag_n})</td></tr>
 <tr><td>Método viejo</td><td>${n(j.legacy_px,1)} px = ${n(j.legacy_mm)} mm (error ${sg(j.legacy_error_mm)})</td></tr></table>
 <p class="mute" style="margin:6px 0 0">${j.ig_file||'sin stream IG para esta hora'}</p></div>
 <div class="card"><b>Registrado en vivo</b><table>${live}</table></div></div></div>`}
function addRow(j,i){const tr=document.createElement('tr');tr.onclick=()=>show(results[i]);
 tr.innerHTML=`<td>${j.name.replace(/_(raw|binary)\.png$/i,'')}</td><td>${n(j.camera_mm)}</td><td>${n(j.ig_lag_mm)}</td><td>${sg(j.error_mm)}</td><td>${n(j.legacy_mm)}</td><td>${n(j.angle_deg,1)}°</td><td>${n(j.sharpness,2)}</td><td>${j.valid?'<span class="ok">ok</span>':'<span class="bad">'+j.reason+'</span>'}</td>`;
 hist.prepend(tr)}
</script></body></html>"""


def make_handler(data):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            cal = fw.load_calibration()
            page = PAGE.replace("__LAG__", "%g" % default_lag()).replace("__CAL__", html.escape(repr(cal) if cal else "none"))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

        def do_POST(self):
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            try:
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                lag = float(q.get("lag", ["2"])[0] or 0)
                result = analyse(data, q.get("name", ["frame.png"])[0], body, lag)
            except Exception as exc:
                result = {"error": "%s: %s" % (type(exc).__name__, exc)}
            self._send(200, json.dumps(result).encode("utf-8"), "application/json")
    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--results", default=fw.paths.results_dir(), help="folder with the runs (searched recursively)")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    data = Data(os.path.abspath(args.results))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(data))
    url = "http://localhost:%d" % args.port
    print("Fiber Frame Inspector at %s  (Ctrl+C to stop)" % url)
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
