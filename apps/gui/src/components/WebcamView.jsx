import { useSyncExternalStore } from 'react'

// Cameras of the FrED in the Digital Twin view: the microscope (the measuring camera) and the overview webcam, side by
// side. The shadow twin relays the newest frame of each ({"frame": {"cam", ...}} lines, up to 5 per second per camera),
// whether each streams ({"camera", "cam"}), and the clips written for each fault ({"clip"}, twin/video.py). Lines
// without cam are the microscope's. A store of its own so a frame repaints this view only, not the charts.
export const CAMERAS = [
  { id: 'microscope', label: 'Microscope', off: 'Not streaming: the camera is not connected or Start Camera Feed is off on the FrED.' },
  { id: 'webcam', label: 'Webcam', off: 'Not streaming: no USB webcam besides the microscope on the Pi (FRED3_WEBCAM in fred.env picks one).' },
]

const blank = () => ({ on: null, frame: null, frames: 0, since: 0 })

export function cameraStore() {
  let state = { cams: { microscope: blank(), webcam: blank() }, clips: [] }
  const listeners = new Set()
  const set = (patch) => { state = { ...state, ...patch }; for (const fn of listeners) fn() }
  const setCam = (id, patch) => set({ cams: { ...state.cams, [id]: { ...(state.cams[id] || blank()), ...patch } } })
  return {
    get: () => state,
    subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn) },
    reset: () => set({ cams: { microscope: blank(), webcam: blank() }, clips: [] }),
    // one message of the live twin; true when it was a camera message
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
      return false
    },
  }
}

const fmt = (value, digits = 1) => (Number.isFinite(value) ? value.toFixed(digits) : '--')

function CameraPane({ spec, cam, connected }) {
  const fps = cam.since && cam.frames > 1 ? (cam.frames - 1) / ((Date.now() - cam.since) / 1000) : null
  let status = 'Waiting for the first frame…'
  if (!connected) status = 'Connect the twin to a FrED.'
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

export default function WebcamView({ store, connected }) {
  const state = useSyncExternalStore(store.subscribe, store.get)
  return (
    <section className="webcam-view" aria-label="Cameras of the FrED">
      <div className="webcam-grid">
        {CAMERAS.map((spec) => <CameraPane key={spec.id} spec={spec} cam={state.cams[spec.id] || blank()} connected={connected} />)}
      </div>
      <div className="webcam-clips">
        <h3 className="ai-subheading">Fault clips</h3>
        <p className="webcam-note">Only faults are saved: from 30 s before a fault starts to 30 s after it ends, both cameras (the webcam in webcam/) with the rows of the machine, the twin and the IG. The rest is only streamed.</p>
        {state.clips.length === 0 && <p className="webcam-note">None in this run yet.</p>}
        {state.clips.map((clip) => (
          <div key={clip.folder} className="webcam-clip">
            <span className="webcam-clip-name">{clip.kind} <span className="ai-muted">#{clip.fault_id}</span></span>
            <span className="webcam-note">
              microscope {clip.frames} frames{clip.video ? ' · video.mp4' : ''} · webcam {clip.webcam_frames || 0} frames{clip.webcam_video ? ' · webcam/video.mp4' : ''} · {clip.rows} rows
            </span>
            <code className="webcam-path">{clip.folder}</code>
          </div>
        ))}
      </div>
    </section>
  )
}
