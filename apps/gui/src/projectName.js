import { useEffect, useState } from 'react'
import { cloud } from './experiments.js'

// Name of the open project, shown in the welcome heading (“… @FrED”) and editable in Settings.
// With a database connected, the name declared there (table "project", supabase/project.sql) wins, so every computer
// connected to it shows the same project. Otherwise, or when the database has no name, it lives with the project:
// "name" in its twin.json, or the app's settings for the app's own twin (/api/project).
export const DEFAULT_PROJECT_NAME = 'FrED'
const EVENT = 'project-name-change'
let cached = null
let source = '' // 'database' | 'local'

async function localName() {
  try {
    const data = await (await fetch('/api/project')).json()
    return (data?.ok && data.display) || DEFAULT_PROJECT_NAME
  } catch {
    return DEFAULT_PROJECT_NAME
  }
}

// The name in the connected database, '' when there is none (no database, no table or no name)
export async function databaseName() {
  if (!cloud) return ''
  try {
    const { data, error } = await cloud.from('project').select('name').limit(1)
    if (error) return ''
    return String(data?.[0]?.name || '').trim()
  } catch {
    return ''
  }
}

export async function readProjectName() {
  const remote = await databaseName()
  source = remote ? 'database' : 'local'
  cached = remote || (await localName())
  return cached
}

export const projectNameSource = () => source

// '' = back to the default (FrED for the app's own twin, the folder name for a project)
export async function saveProjectName(name) {
  const display = String(name || '').trim()
  const response = await fetch('/api/project', {
    method: 'POST',
    body: JSON.stringify({ display }),
    headers: { 'Content-Type': 'application/json', 'X-Twin-Editor': '1' },
  })
  let data
  try { data = await response.json() } catch { data = null }
  if (!data?.ok) throw new Error(data?.error || `Could not save the name (${response.status}). Restart the app if it was open during the update.`)
  cached = data.display || DEFAULT_PROJECT_NAME
  source = 'local'
  let problem = ''
  if (cloud) {
    const { error } = await cloud.from('project').upsert({ id: true, name: display || null, updated_at: new Date().toISOString() })
    if (error) problem = `Saved on this computer only: the database has no "project" table (run supabase/project.sql in its SQL editor) or does not allow renaming it (${error.message}).`
    else if (display) source = 'database'
  }
  window.dispatchEvent(new Event(EVENT))
  if (problem) throw new Error(problem)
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
