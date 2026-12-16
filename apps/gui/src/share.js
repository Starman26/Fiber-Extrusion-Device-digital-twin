import { useSyncExternalStore } from 'react'
import { cloud, cloudId, projectIdOf } from './experiments.js'
import { HIDDEN } from './viewOnly.js'

// Shared sessions: the host's live run goes out on a Realtime Broadcast channel ("session:<code>") of the project's
// database, and viewers who open <viewer page>?s=<code> watch it. One way only: a viewer has no route to
// /api/live/set, so it cannot change the run. Tables: supabase/sessions.sql.
//   host → viewers   head {run, machine, groups, t_end, fred, charts} · rows {run, rows: [{t, row}]} · end {run} · closed
//                    frame {run, frame} · camera {run, cam, camera}   (cameras of the FrED, FRAME_MS apart per camera)
//                    snap {head, ended, cams} · snap_rows {run, rows} · snap_end {run}   (the run so far, for who joins late)
//                    alarm {run, alarm: {id, end_t} | null}   (a failure started or ended, and when it ends on the run's clock; never which one)
//                    game {progress: {done, total}, current: {answered, players} | null, board: [{id, name, points, right, answered, now}]}   (the quiz: how many
//                    failures of the run are over, and the ranking; points only count once their failure has ended)
//   viewer → host    hello · answer {id, name, fault_id, answer, response_ms, actions, answered_at}
// Presence on the same channel: the host is {host: true}, a viewer is {id, name}.

const ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789' // no 0/O, 1/I/L
const SEND_MS = 500      // rows go out in batches
const ROW_GAP_S = 0.19   // at most ~5 rows per second of run time
const RING = 300         // rows of the run so far kept for late viewers (every 2nd, 4th... as it grows)
const CHUNK = 25         // rows per snapshot message (Realtime messages are capped in size)
const CHUNK_MS = 150     // the client sends at most 10 messages per second
const FRAME_MS = 1000    // one frame per second per camera: every message is delivered once per viewer
const FRAME_MAX = 180000 // base64 characters; a larger frame would not fit a Realtime message with room to spare
const BASE_KEY = 'shareUrl'

// What the fault is stays with the host: viewers get neither the fault columns, the twin without the failure, nor the labels (viewOnly.js)

function cleanRow(row) {
  const out = {}
  for (const [key, value] of Object.entries(row)) {
    if (HIDDEN.test(key)) continue
    out[key] = typeof value === 'number' && !Number.isInteger(value) ? Number(value.toPrecision(6)) : value
  }
  return out
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const newCode = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (n) => ALPHABET[n % ALPHABET.length]).join('')
const tablesMissing = (error) => /sessions|schema cache|does not exist|permission denied/i.test(error?.message || '')

// ?s=CODE in the address: this window is a viewer
export function watchCode() {
  try {
    const code = (new URLSearchParams(window.location.search).get('s') || '').trim().toUpperCase()
    return /^[A-Z0-9]{4,12}$/.test(code) ? code : ''
  } catch { return '' }
}

// Where viewers open the app: the hosted viewer page if one is set, else this very address (same computer only)
export function shareBase() {
  let saved = ''
  try { saved = localStorage.getItem(BASE_KEY) || '' } catch { /* storage unavailable */ }
  return saved || import.meta.env.VITE_SHARE_URL || `${window.location.origin}${window.location.pathname}`
}
export function saveShareBase(url) {
  try { if (url.trim()) localStorage.setItem(BASE_KEY, url.trim()); else localStorage.removeItem(BASE_KEY) } catch { /* storage unavailable */ }
}
export const shareLink = (code, base = shareBase()) => `${base}${base.includes('?') ? '&' : '?'}s=${code}`
// The viewer page is built with the database of .env.local: a project connected to another one would share to nobody
export const sharesOtherDatabase = () => Boolean(cloudId && import.meta.env.VITE_SUPABASE_URL && projectIdOf(import.meta.env.VITE_SUPABASE_URL) !== cloudId)

// ---- host ----

const host = {
  session: null,   // {id, code, hostKey, logged}
  channel: null,
  head: null,      // header of the run now on screen (kept after it ends, for late viewers)
  live: false,
  ring: [], stride: 1, seen: 0,
  pending: [], lastT: -Infinity,
  cams: {},        // camera → streaming or not, as last told by the twin
  frameAt: {},     // camera → when its last frame went out
  snapping: false,
  alarm: null,     // {id, kind, end_t} of the failure active now
  kinds: {},       // fault id → kind, of this run: answers are graded here, the viewers never get it
  timer: null, snapTimer: null,
  known: new Map(), // viewers on the channel now: id → name
  names: new Map(), // every viewer of the session: id → the name shown (two viewers never share one)
  peak: 0,
  progress: { done: 0, total: 0 }, // failures of the run: ended / queued in all (cancelled ones do not count)
}

let shown = { code: '', viewers: [], answers: [], busy: false, error: '', note: '', allAnswered: null }
const listeners = new Set()
const show = (patch) => { shown = { ...shown, ...patch }; listeners.forEach((listener) => listener()) }
const subscribe = (listener) => { listeners.add(listener); return () => listeners.delete(listener) }
export const useShare = () => useSyncExternalStore(subscribe, () => shown)

function send(event, payload = {}) {
  if (!host.channel) return
  host.channel.send({ type: 'broadcast', event, payload }).catch(() => {})
}

function keep(item) {
  host.seen += 1
  if ((host.seen - 1) % host.stride) return
  host.ring.push(item)
  if (host.ring.length > RING) {
    host.ring = host.ring.filter((_, i) => i % 2 === 0)
    host.stride *= 2
  }
}

function sendRows() {
  if (!host.pending.length || !host.head) return
  send('rows', { run: host.head.run, rows: host.pending })
  host.pending = []
}

/** Every message of the host's live run passes here, sharing or not: a session started mid-run has the run so far. */
export function shareTap(msg, info = {}) {
  if (msg.ok === true) {
    host.head = {
      run: Math.random().toString(36).slice(2, 10), machine: msg.machine, groups: msg.groups, t_end: msg.t_end,
      fred: Boolean(info.fred), charts: info.charts || null,
    }
    host.live = true
    host.ring = []
    host.stride = 1
    host.seen = 0
    host.pending = []
    host.lastT = -Infinity
    host.cams = {}
    host.frameAt = {}
    host.alarm = null
    host.kinds = {}
    host.progress = { done: 0, total: 0 }
    send('head', host.head)
    sendGame()
    return
  }
  if (Array.isArray(msg.faults)) {
    for (const f of msg.faults) host.kinds[f.id] = f.kind
    const progress = gameProgress(msg.faults)
    const moved = progress.done !== host.progress.done || progress.total !== host.progress.total
    host.progress = progress
    const active = msg.faults.find((f) => f.status === 'active') || null
    if ((active?.id ?? null) !== (host.alarm?.id ?? null)) {
      host.alarm = active ? { id: active.id, kind: active.kind, end_t: Number.isFinite(active.end_t) ? active.end_t : null } : null
      if (host.head) send('alarm', { run: host.head.run, alarm: active ? { id: active.id, end_t: host.alarm.end_t } : null })
      sendGame()
    } else if (moved) sendGame()
    return
  }
  if (msg.frame) {
    const cam = msg.frame.cam || 'microscope'
    host.cams[cam] = true
    const now = Date.now()
    if (!host.channel || !host.head || host.snapping || now - (host.frameAt[cam] || 0) < FRAME_MS) return
    if (String(msg.frame.jpeg || '').length > FRAME_MAX) return
    host.frameAt[cam] = now
    send('frame', { run: host.head.run, frame: msg.frame })
    return
  }
  if (msg.camera !== undefined && !msg.row) {
    const cam = msg.cam || 'microscope'
    host.cams[cam] = Boolean(msg.camera)
    if (host.head) send('camera', { run: host.head.run, cam, camera: Boolean(msg.camera) })
    return
  }
  if (msg.row && host.head && host.live) {
    if (msg.t >= host.lastT && msg.t - host.lastT < ROW_GAP_S) return
    host.lastT = msg.t
    const item = { t: msg.t, row: cleanRow(msg.row) }
    keep(item)
    if (host.channel) host.pending.push(item)
    return
  }
  if (msg.end || msg.exit !== undefined || msg.ok === false) shareEnd()
}

/** The run on screen stopped (ended, stopped, disconnected or cleared). */
export function shareEnd() {
  if (!host.head || !host.live) return
  host.live = false
  sendRows()
  if (host.alarm) { host.alarm = null; send('alarm', { run: host.head.run, alarm: null }) }
  send('end', { run: host.head.run })
  sendGame()
}

// ---- the quiz: progress and ranking ----

/** {done, total} of a run's failure queue: cancelled ones are not part of the game. */
export function gameProgress(faults = []) {
  const counted = faults.filter((f) => f.status !== 'cancelled')
  return { done: counted.filter((f) => f.status === 'done').length, total: counted.length }
}

/** A right answer is worth 100, plus up to 50 for speed (one point less every 2 s after the alarm). */
export const answerPoints = (a) => (a.correct ? 100 + Math.max(0, 50 - Math.floor((a.response_ms || 0) / 2000)) : 0)

/**
 * The ranking: everyone here or who answered, most points first. An answer counts only once its failure is over
 * (pending), so the board never tells the others whether the answer to the failure on now was right.
 */
export function gameBoard(answers, people = [], pending = () => false) {
  const rows = new Map()
  const row = (id, name) => {
    if (!rows.has(id)) rows.set(id, { id, name, points: 0, right: 0, answered: 0 })
    return rows.get(id)
  }
  for (const [id, name] of people) row(id, name)
  for (const a of answers) {
    if (pending(a)) continue
    const r = row(a.participant, a.who)
    r.answered += 1
    if (a.correct) r.right += 1
    r.points += answerPoints(a)
  }
  return [...rows.values()].sort((a, b) => b.points - a.points || a.name.localeCompare(b.name))
}

// current: while a failure is on, how many of the players here now have answered it. When all of them have,
// shown.allAnswered names it and the host's twin ends it (PlaybackTwin).
function sendGame() {
  if (!host.channel) return
  const run = host.head?.run
  const pending = (a) => a.run === run && host.alarm && a.fault_id === host.alarm.id
  const done = new Set(shown.answers.filter(pending).map((a) => a.participant))
  const players = [...host.known.keys()]
  const current = host.alarm ? { answered: players.filter((id) => done.has(id)).length, players: players.length } : null
  if (current && current.players && current.answered === current.players && (shown.allAnswered?.id !== host.alarm.id || shown.allAnswered?.run !== run)) {
    show({ allAnswered: { run, id: host.alarm.id } })
  }
  const board = gameBoard(shown.answers, host.known, pending).slice(0, 20).map((b) => ({ ...b, now: done.has(b.id) }))
  send('game', { progress: host.progress, current, board })
}

// A viewer's answer: graded here with the failure that was really on, shown to the host and kept in session_responses
function takeAnswer(payload) {
  const session = host.session
  if (!session || !host.head || !payload?.id || typeof payload.answer !== 'string') return
  const run = host.head.run
  if (shown.answers.some((a) => a.participant === payload.id && a.run === run && a.fault_id === payload.fault_id)) return
  const truth = host.kinds[payload.fault_id] ?? null
  const answer = {
    who: nameOf(payload.id, payload.name), participant: payload.id, session: session.code, run, fault_id: payload.fault_id,
    truth, answer: payload.answer.slice(0, 60), correct: truth !== null && payload.answer === truth,
    response_ms: Math.max(0, Math.round(Number(payload.response_ms) || 0)),
    actions: Array.isArray(payload.actions) ? payload.actions.slice(0, 200) : [], answered_at: payload.answered_at || new Date().toISOString(),
  }
  show({ answers: [...shown.answers, answer] })
  sendGame()
  if (session.logged) {
    cloud.from('session_responses').insert({
      session_id: session.id, participant_id: answer.participant, name: answer.who, run, fault_no: answer.fault_id, fault: truth,
      answer: answer.answer, correct: answer.correct, response_ms: answer.response_ms, actions: answer.actions,
    }).then(() => {}, () => {})
  }
}

async function sendSnapshot() {
  host.snapTimer = null
  const channel = host.channel
  if (!channel) return
  const head = host.head
  send('snap', { head, ended: !host.live, cams: host.cams, alarm: host.alarm ? { id: host.alarm.id, end_t: host.alarm.end_t } : null })
  if (!head) { sendGame(); return }
  host.snapping = true // frames wait: the run so far goes first
  try {
  const rows = host.ring.slice()
  for (let i = 0; i < rows.length; i += CHUNK) {
    await sleep(CHUNK_MS)
    if (host.channel !== channel || host.head !== head) return
    send('snap_rows', { run: head.run, rows: rows.slice(i, i + CHUNK) })
  }
  await sleep(CHUNK_MS)
  if (host.channel === channel) { send('snap_end', { run: head.run }); sendGame() }
  } finally { host.snapping = false }
}

// Two viewers who type the same name are told apart (pepe, pepe 2); one who comes back keeps its own
function nameOf(id, typed) {
  const base = String(typed || 'Viewer').trim().slice(0, 40) || 'Viewer'
  const had = host.names.get(id)
  if (had && (had === base || had.startsWith(`${base} `))) return had
  const taken = new Set([...host.names].filter(([other]) => other !== id).map(([, name]) => name))
  let name = base
  for (let n = 2; taken.has(name); n += 1) name = `${base} ${n}`
  host.names.set(id, name)
  return name
}

function readViewers() {
  const channel = host.channel
  if (!channel) return
  const now = new Map()
  for (const metas of Object.values(channel.presenceState())) {
    for (const meta of metas) if (!meta.host && meta.id) now.set(meta.id, nameOf(meta.id, meta.name))
  }
  const session = host.session
  if (session?.logged) {
    const mark = (id, here) => cloud.rpc('mark_participant', { p_session: session.id, p_host_key: session.hostKey, p_participant: id, p_here: here }).then(() => {}, () => {})
    for (const id of host.known.keys()) if (!now.has(id)) mark(id, false)
    for (const id of now.keys()) if (!host.known.has(id)) mark(id, true)
  }
  host.known = now
  host.peak = Math.max(host.peak, now.size)
  show({ viewers: [...now.values()].sort((a, b) => a.localeCompare(b)) })
  sendGame()
}

export async function startShare() {
  if (host.channel || shown.busy) return
  if (!cloud) { show({ error: 'Connect a database first (Settings → Project Settings): the session travels through it.' }); return }
  show({ busy: true, error: '', note: '' })
  const session = { id: crypto.randomUUID(), code: newCode(), hostKey: crypto.randomUUID(), logged: true }
  const { error } = await cloud.from('sessions').insert({
    id: session.id, code: session.code, host_key: session.hostKey,
    machine: host.head?.machine ?? null, source: host.head ? (host.head.fred ? 'fred' : 'twin') : null,
  })
  let note = ''
  if (error) {
    session.logged = false
    note = tablesMissing(error)
      ? 'Viewers can watch, but who watched is not being recorded: run supabase/sessions.sql in the SQL editor of the database.'
      : `Viewers can watch, but the session could not be recorded: ${error.message}`
  }
  const channel = cloud.channel(`session:${session.code}`, { config: { broadcast: { self: false }, presence: { key: 'host' } } })
  channel.on('broadcast', { event: 'hello' }, () => { if (!host.snapTimer) host.snapTimer = setTimeout(sendSnapshot, 800) })
  channel.on('broadcast', { event: 'answer' }, ({ payload }) => takeAnswer(payload))
  channel.on('presence', { event: 'sync' }, readViewers)
  try {
    await new Promise((resolve, reject) => {
      channel.subscribe((status) => {
        if (status === 'SUBSCRIBED') resolve()
        else if (status === 'CHANNEL_ERROR' || status === 'TIMED_OUT') reject(new Error('could not open the Realtime channel of the database'))
      })
    })
    await channel.track({ host: true })
  } catch (e) {
    cloud.removeChannel(channel)
    if (session.logged) cloud.rpc('close_session', { p_session: session.id, p_host_key: session.hostKey, p_peak: 0 }).then(() => {}, () => {})
    show({ busy: false, error: e.message || String(e) })
    return
  }
  host.session = session
  host.channel = channel
  host.known = new Map()
  host.names = new Map()
  host.peak = 0
  host.pending = []
  host.timer = setInterval(sendRows, SEND_MS)
  show({ busy: false, code: session.code, viewers: [], answers: [], note })
}

export async function stopShare() {
  const { channel, session } = host
  if (!channel) return
  send('closed')
  clearInterval(host.timer)
  clearTimeout(host.snapTimer)
  host.timer = null
  host.snapTimer = null
  host.channel = null
  host.session = null
  host.pending = []
  show({ code: '', viewers: [], note: '', error: '' })
  if (session?.logged) await cloud.rpc('close_session', { p_session: session.id, p_host_key: session.hostKey, p_peak: host.peak }).then(() => {}, () => {})
  await sleep(200) // lets "closed" leave before the socket goes
  cloud.removeChannel(channel)
}

if (typeof window !== 'undefined') window.addEventListener('pagehide', () => { stopShare() })

// ---- viewer ----

/** { state: 'open' | 'ended' | 'missing' | 'unknown', id } of the session with this code ('unknown': no tables, join anyway). */
export async function findSession(code) {
  if (!cloud) return { state: 'nodb' }
  const { data, error } = await cloud.from('sessions').select('id,ended_at').eq('code', code).maybeSingle()
  if (error) return { state: 'unknown' }
  if (!data) return { state: 'missing' }
  return { state: data.ended_at ? 'ended' : 'open', id: data.id }
}

function participantId(code) {
  const key = `watch-${code}`
  try {
    const saved = sessionStorage.getItem(key)
    if (saved) return saved
    const id = crypto.randomUUID()
    sessionStorage.setItem(key, id)
    return id
  } catch { return crypto.randomUUID() }
}

/**
 * Joins a session as a viewer. Returns a feed: set feed.onmessage to get {head}, {t, row, label}, {frame}, {camera, cam} and {end}, in the
 * shape of the live twin's own events; onStatus gets {hostOn, viewers, closed}. feed.close() leaves.
 */
export function watchSession(code, name, { sessionId = null, onStatus = () => {} } = {}) {
  const me = participantId(code)
  const feed = { me, onmessage: null, answer: () => {}, close: () => {} }
  const emit = (msg) => feed.onmessage?.(msg)
  let run = null
  let lastT = -Infinity
  let synced = false
  let snap = null       // {head, ended, rows} while the run so far is arriving
  let early = []        // live rows that came before it finished
  let hostOn = false
  let closed = false
  const status = (patch = {}) => onStatus({ hostOn, closed, ...patch })

  const begin = (head) => { run = head.run; lastT = -Infinity; emit({ head }) }
  const pass = (rows) => {
    for (const item of rows) {
      if (!(item.t > lastT)) continue
      lastT = item.t
      emit({ t: item.t, row: item.row, label: '' })
    }
  }

  const channel = cloud.channel(`session:${code}`, { config: { broadcast: { self: false }, presence: { key: me } } })
  const hello = () => { channel.send({ type: 'broadcast', event: 'hello', payload: {} }).catch(() => {}) }

  channel.on('broadcast', { event: 'head' }, ({ payload }) => { synced = true; snap = null; early = []; begin(payload) })
  channel.on('broadcast', { event: 'rows' }, ({ payload }) => {
    if (synced && payload.run === run) pass(payload.rows)
    else early.push(...payload.rows.map((item) => ({ ...item, run: payload.run })))
  })
  channel.on('broadcast', { event: 'end' }, ({ payload }) => { if (synced && payload.run === run) emit({ end: true }) })
  channel.on('broadcast', { event: 'frame' }, ({ payload }) => { if (synced && payload.run === run) emit({ frame: payload.frame }) })
  channel.on('broadcast', { event: 'camera' }, ({ payload }) => { if (synced && payload.run === run) emit({ camera: payload.camera, cam: payload.cam }) })
  channel.on('broadcast', { event: 'alarm' }, ({ payload }) => { if (synced && payload.run === run) emit({ alarm: payload.alarm }) })
  channel.on('broadcast', { event: 'closed' }, () => { closed = true; status() })
  channel.on('broadcast', { event: 'game' }, ({ payload }) => emit({ game: payload }))
  channel.on('broadcast', { event: 'snap' }, ({ payload }) => {
    if (synced) return // another viewer's snapshot
    if (!payload.head) { synced = true; early = []; return } // the host has no run yet: its head comes when it starts one
    snap = { head: payload.head, ended: payload.ended, cams: payload.cams || {}, alarm: payload.alarm || null, rows: [] }
  })
  channel.on('broadcast', { event: 'snap_rows' }, ({ payload }) => { if (snap && payload.run === snap.head.run) snap.rows.push(...payload.rows) })
  channel.on('broadcast', { event: 'snap_end' }, ({ payload }) => {
    if (!snap || payload.run !== snap.head.run) return
    begin(snap.head)
    for (const [cam, on] of Object.entries(snap.cams)) emit({ camera: on, cam })
    pass([...snap.rows, ...early.filter((item) => item.run === snap.head.run)].sort((a, b) => a.t - b.t))
    emit({ alarm: snap.ended ? null : snap.alarm })
    if (snap.ended) emit({ end: true })
    synced = true
    snap = null
    early = []
  })
  channel.on('presence', { event: 'sync' }, () => {
    let viewers = 0
    let there = false
    for (const metas of Object.values(channel.presenceState())) {
      for (const meta of metas) { if (meta.host) there = true; else viewers += 1 }
    }
    if (there && !hostOn && !synced) hello()
    hostOn = there
    if (there) closed = false
    status({ viewers })
  })
  channel.subscribe((state) => {
    if (state !== 'SUBSCRIBED') return
    channel.track({ id: me, name })
    hello()
  })
  // The host's answer can be lost (it was busy, the network blinked): ask again until the run so far is here
  const retry = setInterval(() => { if (!synced && !snap && hostOn) hello() }, 5000)

  if (sessionId) cloud.from('session_participants').insert({ id: me, session_id: sessionId, name }).then(() => {}, () => {}) // a reload inserts the same id again: refused, fine

  // {fault_id, answer, response_ms, actions, answered_at}: which failure this viewer says it is
  feed.answer = (record) => { channel.send({ type: 'broadcast', event: 'answer', payload: { ...record, id: me, name } }).catch(() => {}) }
  feed.close = () => { clearInterval(retry); feed.onmessage = null; cloud.removeChannel(channel) }
  return feed
}
