import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY

export const cloud = url && key ? createClient(url, key) : null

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

export async function downloadExperiment(storagePath) {
  const { data, error } = await cloud.storage.from('experiments').download(storagePath)
  if (error) throw error
  return data.text()
}
