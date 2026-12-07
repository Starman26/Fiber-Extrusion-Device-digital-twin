import { createClient } from '@supabase/supabase-js'

// The project's database: the one saved in Settings → Project Settings (/api/database), else the
// VITE_SUPABASE_* of apps/gui/.env.local. Set once by connectCloud() before the app renders.
export let cloud = null
export let cloudId = ''
export let cloudSource = '' // 'settings' | 'env' | ''

// Supabase project id: the subdomain of https://<id>.supabase.co, or the host for a self-hosted URL
export function projectIdOf(url) {
  try {
    const host = new URL(url).hostname
    return host.endsWith('.supabase.co') ? host.split('.')[0] : host
  } catch { return '' }
}

export async function readDatabase() {
  try {
    const data = await (await fetch('/api/database')).json()
    return data?.ok ? data : null
  } catch { return null }
}

export async function connectCloud() {
  const saved = await readDatabase()
  let url = saved?.url
  let key = saved?.key
  cloudSource = url && key ? 'settings' : ''
  if (!cloudSource) {
    url = import.meta.env.VITE_SUPABASE_URL
    key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
    cloudSource = url && key ? 'env' : ''
  }
  cloud = cloudSource ? createClient(url, key) : null
  cloudId = cloud ? projectIdOf(url) : ''
}

// POST { project, key } to connect the open project, {} to disconnect it
export async function saveDatabase(body) {
  const response = await fetch('/api/database', {
    method: 'POST',
    body: JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', 'X-Twin-Editor': '1' },
  })
  let data
  try { data = await response.json() } catch { data = null }
  if (!data?.ok) throw new Error(data?.error || `Could not save the database (${response.status}). Restart the app if it was open during the update.`)
  return data
}

// Reachability check before saving: the experiments table with this URL and key
export async function testDatabase(url, key) {
  const { error } = await createClient(url, key).from('experiments').select('id').limit(1)
  return error ? error.message || String(error) : ''
}

const columns = 'id,name,notes,filename,created_at,duration_s,bytes,sample_count,storage_path,content_sha256'

async function csvHash(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

export async function findExperiment(text) {
  if (!cloud || !text) return null
  const hash = await csvHash(text)
  const { data, error } = await cloud.from('experiments').select('id').eq('content_sha256', hash).limit(1)
  if (error) throw error
  return data?.[0] ?? null
}

export async function listExperiments() {
  const { data, error } = await cloud.from('experiments').select(columns).order('created_at', { ascending: false })
  if (error) throw error
  return data ?? []
}

export async function uploadExperiment({ name, notes, filename, text, durationS, sampleCount }) {
  const id = crypto.randomUUID()
  const storagePath = `${id}.csv`
  const content_sha256 = await csvHash(text)
  const body = new Blob([text], { type: 'text/csv' })
  const uploaded = await cloud.storage.from('experiments').upload(storagePath, body, {
    contentType: 'text/csv',
    upsert: false,
  })
  if (uploaded.error) throw uploaded.error
  const row = {
    id,
    name: name.trim(),
    notes: notes.trim() || null,
    filename: filename || `${name.trim()}.csv`,
    storage_path: storagePath,
    bytes: body.size,
    duration_s: durationS,
    sample_count: sampleCount,
    content_sha256,
  }
  const inserted = await cloud.from('experiments').insert(row).select(columns).single()
  if (inserted.error) {
    await cloud.storage.from('experiments').remove([storagePath])
    throw inserted.error
  }
  return inserted.data
}

export async function renameExperiment(id, name) {
  const { data, error } = await cloud.from('experiments').update({ name: name.trim() }).eq('id', id).select(columns)
  if (error) throw error
  if (!data?.length) throw new Error('Rename was not saved (no permission to update this experiment).')
  return data[0]
}

// Sessions are several MB, so a dropped connection is retried before giving up
export async function downloadExperiment(storagePath, attempts = 3) {
  let failure
  for (let i = 0; i < attempts; i += 1) {
    if (i) await new Promise((resolve) => setTimeout(resolve, 1500 * i))
    try {
      // A signed link read without the browser cache: the plain storage download
      // was being cut off partway for some sessions
      const { data, error } = await cloud.storage.from('experiments').createSignedUrl(storagePath, 600)
      if (error) throw error
      const response = await fetch(data.signedUrl, { cache: 'no-store' })
      if (!response.ok) throw new Error(`server answered ${response.status}`)
      return await response.text()
    } catch (error) {
      failure = error
    }
  }
  throw new Error(`Could not download the session after ${attempts} tries (${failure?.message || 'network error'}). Check the connection and try again.`)
}
