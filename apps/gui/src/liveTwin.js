const asJson = async (r) => {
  const body = await r.json()
  if (!r.ok || body.ok === false) throw new Error(body.error || `request failed (${r.status})`)
  return body
}

const postJson = (url, body) =>
  fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(asJson)

// liveCommand cmds: set, pause, resume, stop
export const startLive = (request) => postJson('/api/live/start', request)

export const liveEvents = (id) => new EventSource(`/api/live/events?id=${encodeURIComponent(id)}`)

export const liveCommand = (id, command) => postJson('/api/live/set', { id, ...command })

// request: {host, port} of the Pi or {replay: csvPath, speed}
export const startFred = (request) => postJson('/api/live/start', { kind: 'fred', ...request })

// Reply event: {actuated} or {refused}
export const actuateFred = (id, set) => liveCommand(id, { cmd: 'actuate', set })

// phase: extrusion_ok | fiber_broke | insufficient_material | other | waiting. Reply: {phase_ack} or {refused}
export const fredPhase = (id, phase, note = '') => liveCommand(id, { cmd: 'phase', phase, note })

// Faults from twin/faults/catalog.py. Start 10-20 s after queueing, last duration_s (default random 2-4 min). Queue event: {faults: [...]}
export const fredFault = (id, kind, { twin = true, physical = false, duration_s = null } = {}) =>
  liveCommand(id, { cmd: 'fault', kind, twin, physical, ...(duration_s ? { duration_s } : {}) })
export const cancelFault = (id, faultId) => liveCommand(id, { cmd: 'fault_cancel', fault_id: faultId })   // not "id": that is the run
// A queued fault skips its random wait (it goes next if another one is active)
export const startFaultNow = (id, faultId) => liveCommand(id, { cmd: 'fault_now', fault_id: faultId })

// Run CSVs in outputs/
export const runFileText = async (name) => {
  const r = await fetch(`/api/live/file?name=${encodeURIComponent(name)}`)
  if (!r.ok) {
    let message = `could not read ${name} (${r.status})`
    try { message = (await r.json()).error || message } catch { /* not json */ }
    throw new Error(message)
  }
  return r.text()
}

export const deleteRunFile = (name) => postJson('/api/live/delete', { name })
