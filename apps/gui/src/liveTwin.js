const asJson = async (r) => {
  const body = await r.json()
  if (!r.ok || body.ok === false) throw new Error(body.error || `request failed (${r.status})`)
  return body
}

const postJson = (url, body) =>
  fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(asJson)

// Live twin: startLive returns {id}, liveEvents streams the rows, liveCommand sends set/pause/resume/stop.
export const startLive = (request) => postJson('/api/live/start', request)

export const liveEvents = (id) => new EventSource(`/api/live/events?id=${encodeURIComponent(id)}`)

export const liveCommand = (id, command) => postJson('/api/live/set', { id, ...command })
