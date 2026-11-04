const path = require('path')
const { spawn } = require('child_process')

const live = new Map()
const children = new Set()
let liveSeq = 0

const track = (child) => {
  children.add(child)
  child.on('close', () => children.delete(child))
  return child
}

const killAll = () => {
  for (const child of children) {
    try { child.kill() } catch { /* already gone */ }
  }
}

const readBody = (req) => new Promise((resolve, reject) => {
  const chunks = []
  req.on('data', (chunk) => chunks.push(chunk))
  req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')))
  req.on('error', reject)
})

const fail = (res, error, stderr) => {
  if (res.writableEnded) return
  res.statusCode = 500
  res.setHeader('Content-Type', 'application/json')
  res.end(JSON.stringify({ ok: false, error: (stderr || error.message || String(error)).trim() }))
}

const pyEnv = () => ({
  ...process.env,
  PYTHONUTF8: '1',
  PYTHONIOENCODING: 'utf-8',
  PYTHONUNBUFFERED: '1',
  PYTHONDONTWRITEBYTECODE: '1',
  PYTHONNOUSERSITE: '1'
})

function handleApi(req, res, options) {
  let url
  try {
    url = new URL(req.url, 'http://127.0.0.1')
  } catch {
    return false
  }
  if (!url.pathname.startsWith('/api/')) return false
  Promise.resolve(dispatch(url, req, res, options)).catch((error) => fail(res, error))
  return true
}

async function dispatch(url, req, res, options) {
  const { root, python } = options
  const liveScript = path.join(root, 'apps', 'scripts', 'live_twin.py')
  const route = url.pathname
  res.setHeader('Content-Type', 'application/json')

  if (route === '/api/live/start') {
    if (req.method !== 'POST') { res.statusCode = 405; res.end(); return }
    const body = await readBody(req)
    const id = String(++liveSeq)
    const child = track(spawn(python, ['-u', liveScript], { cwd: root, windowsHide: true, env: pyEnv() }))
    const run = { child, lines: [], clients: new Set(), done: false }
    live.set(id, run)
    let buffer = ''
    child.stdout.on('data', (chunk) => {
      buffer += chunk.toString()
      let k
      while ((k = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, k).trim()
        buffer = buffer.slice(k + 1)
        if (!line) continue
        run.lines.push(line)
        for (const client of run.clients) client.write(`data: ${line}\n\n`)
      }
    })
    let stderr = ''
    child.stderr.on('data', (chunk) => { stderr += chunk.toString() })
    child.on('close', (code) => {
      run.done = true
      const tail = JSON.stringify({ exit: code, stderr: stderr.trim().split('\n').slice(-3).join('\n') })
      run.lines.push(tail)
      for (const client of run.clients) { client.write(`data: ${tail}\n\n`); client.end() }
      run.clients.clear()
      setTimeout(() => live.delete(id), 60000)
    })
    child.stdin.write(body.trim() + '\n')
    res.end(JSON.stringify({ ok: true, id }))
    return
  }

  if (route === '/api/live/events') {
    const id = url.searchParams.get('id')
    const run = live.get(id)
    if (!run) { res.statusCode = 404; res.end(JSON.stringify({ ok: false, error: 'no such live run' })); return }
    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' })
    for (const line of run.lines) res.write(`data: ${line}\n\n`)
    if (run.done) { res.end(); return }
    run.clients.add(res)
    req.on('close', () => run.clients.delete(res))
    return
  }

  if (route === '/api/live/set') {
    if (req.method !== 'POST') { res.statusCode = 405; res.end(); return }
    const body = await readBody(req)
    let payload
    try {
      payload = JSON.parse(body || '{}')
    } catch (error) {
      fail(res, error)
      return
    }
    const { id, ...command } = payload
    const run = live.get(String(id))
    if (!run || run.done) { res.statusCode = 409; res.end(JSON.stringify({ ok: false, error: 'the live run has ended' })); return }
    run.child.stdin.write(JSON.stringify(command) + '\n')
    res.end(JSON.stringify({ ok: true }))
    return
  }

  res.statusCode = 404
  res.end(JSON.stringify({ ok: false, error: 'unknown api route' }))
}

function attachApi(middlewares, options) {
  middlewares.use((req, res, next) => {
    if (!handleApi(req, res, options)) next()
  })
}

module.exports = { handleApi, attachApi, killAll }
