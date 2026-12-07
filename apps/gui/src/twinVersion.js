import { useEffect, useState } from 'react'

// Version of the twin model (twin/versions.json via /api/twin/version). Asking registers a new version when the
// twin code changed, so call fetchTwinVersion() at the start of a run and after saving twin code.
let state = { version: null, history: [], error: '' }
const listeners = new Set()

export async function fetchTwinVersion() {
  try {
    const res = await fetch('/api/twin/version')
    const data = await res.json()
    state = data.ok
      ? { version: data.version, history: data.history || [], error: '' }
      : { ...state, error: data.error || 'Could not read the twin version.' }
  } catch (error) {
    state = { ...state, error: error.message }
  }
  for (const listener of listeners) listener(state)
  return state.version
}

export function useTwinVersion() {
  const [value, setValue] = useState(state)
  useEffect(() => {
    listeners.add(setValue)
    if (!state.version) fetchTwinVersion()
    return () => { listeners.delete(setValue) }
  }, [])
  return value
}

export function findVersion(history, label) {
  const bare = String(label || '').replace(/^v/i, '')
  return history.find((entry) => entry.version === bare) || null
}
