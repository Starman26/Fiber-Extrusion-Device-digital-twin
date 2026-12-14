// Fault clips of a FrED run (twin/video.py, outputs/failures/<run>/fault_<id>_<kind>/) next to its saved experiment:
// one file per fault in the experiments bucket, at <experiment id>/clips/<fault folder>.fredclip, packed by
// /api/clips/bundle (both cameras' JPEGs, rows.csv, fault.json, failure.json, report.md). The local folders stay.

export const CLIP_EXT = '.fredclip'

export const clipsPrefix = (experimentId) => `${experimentId}/clips`

// Uploads every clip of runFile for the experiment; onStep(text) reports progress. Returns the storage paths.
export async function uploadRunClips(cloud, experimentId, runFile, onStep = () => {}) {
  const answer = await fetch(`/api/clips/of-run?file=${encodeURIComponent(runFile)}`)
  if (!(answer.headers.get('content-type') || '').includes('json')) {
    throw new Error('the fault clips could not be listed: restart the app (npm run dev) so its server has the clip routes')
  }
  const list = await answer.json()
  if (!list.ok) throw new Error(list.error || 'the fault clips could not be listed')
  const saved = []
  for (const [k, clip] of list.clips.entries()) {
    onStep(`Uploading fault clip ${k + 1} of ${list.clips.length} (${clip.name})…`)
    const response = await fetch(`/api/clips/bundle?folder=${encodeURIComponent(clip.folder)}`)
    if (!response.ok) throw new Error(`the clip ${clip.name} could not be read`)
    const body = new Blob([await response.arrayBuffer()], { type: 'application/octet-stream' })
    const where = `${clipsPrefix(experimentId)}/${clip.name}${CLIP_EXT}`
    const uploaded = await cloud.storage.from('experiments').upload(where, body, { contentType: 'application/octet-stream', upsert: true })
    if (uploaded.error) throw new Error(`the clip ${clip.name} was not uploaded: ${uploaded.error.message || uploaded.error}`)
    saved.push(where)
  }
  return saved
}

// The clips saved with an experiment: [{name, path}]
export async function listRunClips(cloud, experimentId) {
  const { data, error } = await cloud.storage.from('experiments').list(clipsPrefix(experimentId))
  if (error) throw error
  return (data || []).filter((f) => f.name.endsWith(CLIP_EXT)).map((f) => ({ name: f.name.slice(0, -CLIP_EXT.length), path: `${clipsPrefix(experimentId)}/${f.name}` }))
}

// A .fredclip read back: {fault, failure, report_md, rows_csv, cams: {cam: [{n, t, ..., jpeg: Blob}]}}
export function readClipBundle(buffer) {
  const view = new DataView(buffer)
  const size = view.getUint32(0)
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, size)))
  const start = 4 + size
  const cams = {}
  for (const [cam, frames] of Object.entries(header.cams || {})) {
    cams[cam] = frames.map((f) => ({ ...f, jpeg: new Blob([new Uint8Array(buffer, start + f.offset, f.length)], { type: 'image/jpeg' }) }))
  }
  return { ...header, cams }
}
