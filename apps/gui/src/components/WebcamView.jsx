import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'

// Cameras of the FrED in the Digital Twin view: the microscope (the measuring camera) and the overview webcam, side by
// side. The shadow twin relays the newest frame of each ({"frame": {"cam", ...}} lines, up to 5 per second per camera),
// whether each streams ({"camera", "cam"}), and the clips written for each fault ({"clip"}, twin/video.py). Lines
// without cam are the microscope's. A store of its own so a frame repaints this view only, not the charts.
// The fault queue ({"faults"}) and the device time of the rows tell which clips are still being recorded; a written
// clip plays here (both cameras and the rows, /api/clips/*) or opens in the file manager.
export const CAMERAS = [
  { id: 'microscope', label: 'Microscope', off: 'Not streaming: the camera is not connected or Start Camera Feed is off on the FrED.' },
  { id: 'webcam', label: 'Webcam', off: 'Not streaming: no USB webcam besides the microscope on the Pi (FRED3_WEBCAM in fred.env picks one).' },
]
const PRE_S = 30
const POST_S = 30

const blank = () => ({ on: null, frame: null, frames: 0, since: 0 })
const fresh = () => ({ cams: { microscope: blank(), webcam: blank() }, clips: [], faults: [], t: null })

export function cameraStore() {
  let state = fresh()
  let lastT = 0
  const listeners = new Set()
  const set = (patch) => { state = { ...state, ...patch }; for (const fn of listeners) fn() }
  const setCam = (id, patch) => set({ cams: { ...state.cams, [id]: { ...(state.cams[id] || blank()), ...patch } } })
  return {
    get: () => state,
    subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn) },
    reset: () => set(fresh()),
    // one message of the live twin; true when it was a camera message (the fault queue and rows are only looked at)
    take: (msg) => {
      if (msg.frame) {
        const id = msg.frame.cam || 'microscope'
        const cam = state.cams[id] || blank()
        setCam(id, { frame: msg.frame, on: true, frames: cam.frames + 1, since: cam.since || Date.now() })
        return true
      }
      if (msg.camera !== undefined) {
        setCam(msg.cam || 'microscope', msg.camera ? { on: true } : { ...blank(), on: false })
        return true
      }
      if (msg.clip) { set({ clips: [...state.clips, msg.clip] }); return true }
      if (Array.isArray(msg.faults)) set({ faults: msg.faults })
      else if (msg.row && Number.isFinite(msg.t) && Date.now() - lastT > 1000) { lastT = Date.now(); set({ t: msg.t }) }
      return false
    },
  }
}

const fmt = (value, digits = 1) => (Number.isFinite(value) ? value.toFixed(digits) : '--')
const api = (route, folder, extra = '') => `/api/clips/${route}?folder=${encodeURIComponent(folder)}${extra}`

// faults whose clip is not written yet: started (recording) or queued (recording starts PRE_S before they start)
function pendingClips(faults, clips, t) {
  const written = new Set(clips.map((c) => c.fault_id))
  return faults.filter((f) => !written.has(f.id) && ['queued', 'active', 'done'].includes(f.status)).map((f) => {
    if (f.status === 'queued') return { ...f, text: 'queued: its clip starts recording 30 s before it starts' }
    const due = Number.isFinite(f.end_t) ? f.end_t + POST_S : null
    const left = due != null && Number.isFinite(t) ? Math.max(0, due - t) : null
    const phase = f.status === 'active' ? 'active, recording' : 'ended, recording the 30 s after'
    return { ...f, text: `${phase}: the clip is written ${left != null ? `in about ${Math.ceil(left)} s` : '30 s after it ends'}` }
  })
}

function CameraPane({ spec, cam, connected, clips = true }) {
  const fps = cam.since && cam.frames > 1 ? (cam.frames - 1) / ((Date.now() - cam.since) / 1000) : null
  let status = 'Waiting for the first frame…'
  if (!connected) status = clips ? 'Connect the twin to a FrED.' : 'The host is not connected to a FrED.'
  else if (cam.on === false) status = spec.off
  else if (cam.on && cam.frame) status = `t = ${fmt(cam.frame.t)} s · ${cam.frame.w}×${cam.frame.h}${fps ? ` · ${fmt(fps)} fps` : ''}`
  return (
    <figure className="webcam-pane" aria-label={spec.label}>
      <figcaption className="webcam-head">
        <span className={`webcam-dot ${cam.on ? 'on' : cam.on === false ? 'off' : ''}`} aria-hidden="true" />
        <span className="webcam-name">{spec.label}</span>
        <span className="webcam-status" title={status}>{status}</span>
      </figcaption>
      <div className="webcam-stage">
        {cam.on && cam.frame
          ? <img className="webcam-frame" src={`data:image/jpeg;base64,${cam.frame.jpeg}`} alt={`${spec.label} frame at t = ${fmt(cam.frame.t)} s`} />
          : <div className="webcam-empty">{connected && cam.on !== false ? 'No frame yet' : `No ${spec.label.toLowerCase()}`}</div>}
      </div>
    </figure>
  )
}

// index of the last item with t <= at (items sorted by t), or -1
function lastAtOrBefore(items, at, key = 't') {
  let lo = 0, hi = items.length - 1, found = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (items[mid][key] <= at) { found = mid; lo = mid + 1 } else hi = mid - 1
  }
  return found
}

const VALUES = [
  ['diameter_mm', 'D camera', 'mm', 3], ['fiber_diameter_mm_twin', 'D twin', 'mm', 3], ['ig_mm_latest', 'D IG', 'mm', 3],
  ['temperature_filtered_C', 'T', '°C', 1], ['temperature_filtered_C_twin', 'T twin', '°C', 1],
  ['spooler_rpm', 'Spooler', 'rpm', 1], ['spooler_rpm_twin', 'Spooler twin', 'rpm', 1], ['fan_duty_pct', 'Fan', '%', 0],
]

function ClipPlayer({ folder, onClose }) {
  const [clip, setClip] = useState(null)
  const [error, setError] = useState('')
  const [t, setT] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const tRef = useRef(null)
  tRef.current = t

  useEffect(() => {
    let alive = true
    setClip(null); setError(''); setPlaying(false)
    fetch(api('index', folder)).then((r) => r.json()).then((data) => {
      if (!alive) return
      if (!data.ok) { setError(data.error || 'the clip could not be read'); return }
      setClip(data)
      setT(data.fault?.window?.[0] ?? data.rows[0]?.t_s ?? 0)
    }).catch((e) => alive && setError(String(e)))
    return () => { alive = false }
  }, [folder])

  const [t0, t1] = useMemo(() => {
    if (!clip) return [0, 1]
    const w = clip.fault?.window
    if (w) return w
    const all = [...clip.cams.microscope, ...clip.cams.webcam].map((f) => f.t)
    return all.length ? [Math.min(...all), Math.max(...all)] : [0, 1]
  }, [clip])

  useEffect(() => {
    if (!playing) return undefined
    const step = 0.1
    const id = setInterval(() => {
      const next = (tRef.current ?? t0) + step * speed
      if (next >= t1) { setT(t1); setPlaying(false) } else setT(next)
    }, step * 1000)
    return () => clearInterval(id)
  }, [playing, speed, t0, t1])

  if (error) return <div className="clip-player"><p className="webcam-note">{error}</p><button type="button" className="playback-pill" onClick={onClose}>Back to live</button></div>
  if (!clip) return <div className="clip-player"><p className="webcam-note">Loading the clip…</p></div>

  const f = clip.fault || {}
  const span = Math.max(1e-6, t1 - t0)
  const row = clip.rows[lastAtOrBefore(clip.rows, t, 't_s')] || {}
  const inFault = Number.isFinite(f.start_t) && t >= f.start_t && t <= f.end_t
  return (
    <div className="clip-player" aria-label={`Clip of fault ${f.kind}`}>
      <div className="clip-head">
        <span className="webcam-clip-name">{f.label || f.kind} <span className="ai-muted">#{f.fault_id}</span></span>
        <span className={`clip-state ${inFault ? 'on' : ''}`}>{inFault ? 'fault active' : t < f.start_t ? 'before the fault' : 'after the fault'}</span>
        <button type="button" className="playback-pill" onClick={onClose}>Back to live</button>
      </div>
      <div className="webcam-grid">
        {CAMERAS.map((spec) => {
          const frames = clip.cams[spec.id] || []
          const k = lastAtOrBefore(frames, t)
          const frame = frames[Math.max(0, k)]
          return (
            <figure key={spec.id} className="webcam-pane" aria-label={spec.label}>
              <figcaption className="webcam-head">
                <span className="webcam-name">{spec.label}</span>
                <span className="webcam-status">{frames.length ? `${frames.length} frames` : 'not in this clip'}</span>
              </figcaption>
              <div className="webcam-stage">
                {frame
                  ? <img className="webcam-frame" src={api('frame', folder, `&cam=${spec.id}&file=${encodeURIComponent(frame.file)}`)} alt={`${spec.label} at t = ${fmt(frame.t)} s`} />
                  : <div className="webcam-empty">No {spec.label.toLowerCase()}</div>}
              </div>
            </figure>
          )
        })}
      </div>
      <div className="clip-controls">
        <button type="button" className="playback-pill" onClick={() => { if (t >= t1) setT(t0); setPlaying(!playing) }}>{playing ? 'Pause' : 'Play'}</button>
        <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Playback speed">
          {[1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}×</option>)}
        </select>
        <div className="clip-track">
          {Number.isFinite(f.start_t) && (
            <div className="clip-fault-band" style={{ left: `${((f.start_t - t0) / span) * 100}%`, width: `${((f.end_t - f.start_t) / span) * 100}%` }} title="fault active" />
          )}
          <input type="range" min={t0} max={t1} step={0.1} value={t ?? t0} aria-label="Clip time"
            onChange={(e) => { setPlaying(false); setT(Number(e.target.value)) }} />
        </div>
        <span className="clip-time">{fmt((t ?? t0) - (f.start_t ?? t0))} s from the start</span>
      </div>
      <dl className="clip-values">
        {VALUES.filter(([key]) => Number.isFinite(row[key])).map(([key, label, unit, digits]) => (
          <div key={key}><dt>{label}</dt><dd>{fmt(row[key], digits)} {unit}</dd></div>
        ))}
      </dl>
    </div>
  )
}

const openFolder = (folder) => fetch('/api/clips/open', { method: 'POST', body: JSON.stringify({ folder }) }).catch(() => {})

// clips: false for a viewer of a shared session, who has neither the clips (files of the host) nor the names of the faults
export default function WebcamView({ store, connected, clips = true }) {
  const state = useSyncExternalStore(store.subscribe, store.get)
  const [playing, setPlaying] = useState(null)
  const pending = pendingClips(state.faults, state.clips, state.t)
  return (
    <section className="webcam-view" aria-label="Cameras of the FrED">
      {playing
        ? <ClipPlayer folder={playing} onClose={() => setPlaying(null)} />
        : (
          <div className="webcam-grid">
            {CAMERAS.map((spec) => <CameraPane key={spec.id} spec={spec} cam={state.cams[spec.id] || blank()} connected={connected} clips={clips} />)}
          </div>
        )}
      {clips && (
      <div className="webcam-clips">
        <h3 className="ai-subheading">Fault clips</h3>
        <p className="webcam-note">Only faults are saved: from {PRE_S} s before a fault starts to {POST_S} s after it ends, both cameras (the webcam in webcam/) with the rows of the machine, the twin and the IG. The rest is only streamed.</p>
        {pending.map((p) => (
          <div key={`p${p.id}`} className="webcam-clip pending" role="status">
            <span className="webcam-clip-name"><span className="webcam-dot rec" aria-hidden="true" />{p.label || p.kind} <span className="ai-muted">#{p.id}</span></span>
            <span className="webcam-note">{p.text}</span>
          </div>
        ))}
        {state.clips.length === 0 && pending.length === 0 && <p className="webcam-note">None in this run yet.</p>}
        {state.clips.map((clip) => (
          <div key={clip.folder} className={`webcam-clip ${playing === clip.folder ? 'selected' : ''}`}>
            <div className="webcam-clip-row">
              <span className="webcam-clip-name">{clip.kind} <span className="ai-muted">#{clip.fault_id}</span></span>
              <span className="webcam-clip-actions">
                <button type="button" className="playback-pill" onClick={() => setPlaying(clip.folder)}>Play</button>
                <button type="button" className="playback-pill" onClick={() => openFolder(clip.folder)}>Open folder</button>
              </span>
            </div>
            <span className="webcam-note">
              microscope {clip.frames} frames{clip.video ? ' · video.mp4' : ''} · webcam {clip.webcam_frames || 0} frames{clip.webcam_video ? ' · webcam/video.mp4' : ''} · {clip.rows} rows
            </span>
            <code className="webcam-path">{clip.folder}</code>
          </div>
        ))}
      </div>
      )}
    </section>
  )
}
