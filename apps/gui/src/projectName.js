import { useEffect, useState } from 'react'

// Name of the open project, shown in the welcome heading (“… @FrED”) and editable in Settings.
// It lives with the project: "name" in its twin.json, or the app's settings for the app's own twin (/api/project).
export const DEFAULT_PROJECT_NAME = 'FrED'
const EVENT = 'project-name-change'
let cached = null

export async function readProjectName() {
  try {
    const data = await (await fetch('/api/project')).json()
    cached = (data?.ok && data.display) || DEFAULT_PROJECT_NAME
  } catch {
    cached = DEFAULT_PROJECT_NAME
  }
  return cached
}

// '' = back to the default (FrED for the app's own twin, the folder name for a project)
export async function saveProjectName(name) {
  const response = await fetch('/api/project', {
    method: 'POST',
    body: JSON.stringify({ display: String(name || '').trim() }),
    headers: { 'Content-Type': 'application/json', 'X-Twin-Editor': '1' },
  })
  let data
  try { data = await response.json() } catch { data = null }
  if (!data?.ok) throw new Error(data?.error || `Could not save the name (${response.status}). Restart the app if it was open during the update.`)
  cached = data.display || DEFAULT_PROJECT_NAME
  window.dispatchEvent(new Event(EVENT))
  return cached
}

export function useProjectName() {
  const [name, setName] = useState(cached)
  useEffect(() => {
    let live = true
    const update = () => { if (live) setName(cached) }
    if (cached === null) readProjectName().then(update)
    window.addEventListener(EVENT, update)
    return () => { live = false; window.removeEventListener(EVENT, update) }
  }, [])
  return name
}
