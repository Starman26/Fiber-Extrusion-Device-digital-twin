const fs = require('fs')
const os = require('os')
const path = require('path')
const { execFileSync, spawn } = require('child_process')

const live = new Map()
const children = new Set()
let liveSeq = 0
let rootDir = null // project root of the last request, for TWIN_FAULTS_FILE in pyEnv()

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

// Project folder the app works on (made by dtm new): its twin/ replaces the one of the app's repository in every
// Python helper (DTM_PROJECT, apps/scripts/twin_project.py). '' = the app's own twin. Kept in ~/.digital-twin-modeler.
const PROJECT_SETTINGS = path.join(os.homedir(), '.digital-twin-modeler', 'app.json')
const PROJECT_FILES = ['twin.json', 'twin/__init__.py', 'twin/graph.py', 'twin/charts/__init__.py']
let project = null

const projectProblem = (folder) => {
  if (!folder || !fs.existsSync(folder) || !fs.statSync(folder).isDirectory()) return `${folder || 'The path'} is not a folder`
  const missing = PROJECT_FILES.filter((name) => !fs.existsSync(path.join(folder, ...name.split('/'))))
  return missing.length ? `Not a FrED twin project (missing ${missing.join(', ')}). Create one with: dtm new <folder>` : ''
}

const currentProject = () => {
  if (project !== null) return project
  let saved = process.env.DTM_PROJECT || ''
  if (!saved) {
    try { saved = JSON.parse(fs.readFileSync(PROJECT_SETTINGS, 'utf8')).project || '' } catch { saved = '' }
  }
  project = saved && !projectProblem(saved) ? path.resolve(saved) : ''
  return project
}

const readSettings = () => {
  try { return JSON.parse(fs.readFileSync(PROJECT_SETTINGS, 'utf8')) || {} } catch { return {} }
}

const writeSettings = (changes) => {
  fs.mkdirSync(path.dirname(PROJECT_SETTINGS), { recursive: true })
  fs.writeFileSync(PROJECT_SETTINGS, JSON.stringify({ ...readSettings(), ...changes }, null, 2))
}

const setProject = (folder) => {
  project = folder ? path.resolve(folder) : ''
  writeSettings({ project })
}

// Name shown in the app ("Welcome to Digital Twin Modeler @<name>"): "name" of the project's twin.json, or
// "own_name" in ~/.digital-twin-modeler/app.json for the app's own twin (no twin.json there). Default FrED.
const DEFAULT_NAME = 'FrED'

const projectName = () => {
  const folder = currentProject()
  if (!folder) return String(readSettings().own_name || '').trim() || DEFAULT_NAME
  try {
    const name = JSON.parse(fs.readFileSync(path.join(folder, 'twin.json'), 'utf8')).name
    if (typeof name === 'string' && name.trim()) return name.trim()
  } catch { /* unreadable twin.json: the folder name */ }
  return path.basename(folder)
}

// Git repository of the project: its "origin" as host/owner/repo, '' = a local repository (no remote), null = no git
const projectRepo = (folder) => {
  const git = (...args) => execFileSync('git', ['-C', folder, ...args], { encoding: 'utf8', timeout: 3000, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'] }).trim()
  try { git('rev-parse', '--git-dir') } catch { return null }
  let remote = ''
  try { remote = git('remote', 'get-url', 'origin') } catch { return '' }
  return remote
    .replace(/^git@([^:]+):/, '$1/') // git@github.com:owner/repo
    .replace(/^[a-z+]+:\/\/([^@/]*@)?/i, '') // https://user@host/...
    .replace(/\.git$/, '')
}

const setProjectName = (name) => {
  const folder = currentProject()
  if (!folder) { writeSettings({ own_name: name || undefined }); return }
  const file = path.join(folder, 'twin.json')
  const config = JSON.parse(fs.readFileSync(file, 'utf8'))
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new Error('twin.json is not a JSON object')
  config.name = name || path.basename(folder)
  fs.writeFileSync(file, `${JSON.stringify(config, null, 2)}\n`)
}

// Database of the project (Supabase): { url, key } in ~/.digital-twin-modeler/app.json under "databases", one per
// project folder ('' = the app's own twin). Nothing saved = the VITE_SUPABASE_* of apps/gui/.env.local, as before.
const projectDatabase = () => {
  const saved = (readSettings().databases || {})[currentProject()]
  return saved && saved.url && saved.key ? { url: String(saved.url), key: String(saved.key) } : null
}

const setProjectDatabase = (database) => {
  const databases = { ...(readSettings().databases || {}) }
  if (database) databases[currentProject()] = database
  else delete databases[currentProject()]
  writeSettings({ databases })
}

// A bare project id (the "abcd…" of https://abcd….supabase.co) or a full URL -> the project URL
const databaseUrl = (text) => {
  const value = String(text || '').trim().replace(/\/+$/, '')
  if (/^[a-z0-9]{10,40}$/i.test(value)) return `https://${value.toLowerCase()}.supabase.co`
  try {
    const parsed = new URL(value)
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') return parsed.origin
  } catch { /* not a URL */ }
  return ''
}

const pyEnv = () => {
  const env = {
    ...process.env,
    PYTHONUTF8: '1',
    PYTHONIOENCODING: 'utf-8',
    PYTHONUNBUFFERED: '1',
    PYTHONDONTWRITEBYTECODE: '1',
    PYTHONNOUSERSITE: '1'
  }
  if (currentProject()) env.DTM_PROJECT = currentProject()
  else delete env.DTM_PROJECT
  const database = projectDatabase()
  if (database) { env.SUPABASE_URL = database.url; env.SUPABASE_KEY = database.key }
  const faults = path.join(rootDir || '', 'outputs', 'faults.json')
  if (rootDir && fs.existsSync(faults)) env.TWIN_FAULTS_FILE = faults
  return env
}

// Same format as the Pi session files: 20261105_153212
const localStamp = () => {
  const d = new Date()
  const two = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${two(d.getMonth() + 1)}${two(d.getDate())}_${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}`
}

const fredArgs = (root, request, file) => {
  const script = path.join(root, 'apps', 'scripts', 'shadow_twin.py')
  // fault clips (camera, rows, fault.json; twin/video.py) of this run: outputs/failures/shadow_<stamp>/
  const args = ['-u', script, '--save', path.join(root, 'outputs', file), '--clips', path.join(root, 'outputs', 'failures', file.replace(/\.csv$/, ''))]
  if (request.replay) args.push('--replay', String(request.replay), '--speed', String(Number(request.speed) || 1))
  else if (request.saiph) args.push('--saiph', String(request.saiph))
  else args.push('--host', String(request.host), '--port', String(Number(request.port) || 5555))
  return args
}

// Only outputs/shadow_<stamp>.csv
const runFile = (root, name) => {
  const base = path.basename(String(name || ''))
  if (!/^shadow_\d{8}_\d{6}(_\d+)?\.csv$/.test(base)) return null
  return path.join(root, 'outputs', base)
}

// Wait for the writing process to exit
const writerDone = async (file) => {
  for (let i = 0; i < 150; i += 1) {
    const writing = [...live.values()].some((run) => run.file === file && !run.done)
    if (!writing) return true
    await new Promise((resolve) => setTimeout(resolve, 100))
  }
  return false
}

// The Python that has orion-bridge (the one behind the `orion` command), and that command
let orionTools = null
const findOrion = () => {
  if (orionTools) return orionTools
  let exe = null
  for (const dir of String(process.env.PATH || '').split(path.delimiter)) {
    for (const name of ['orion.exe', 'orion']) {
      const candidate = path.join(dir, name)
      if (dir && fs.existsSync(candidate)) { exe = candidate; break }
    }
    if (exe) break
  }
  let python = process.env.ORION_PYTHON || 'python'
  if (!process.env.ORION_PYTHON && exe) {
    const owner = path.join(path.dirname(path.dirname(exe)), 'python.exe')
    if (fs.existsSync(owner)) python = owner
  }
  orionTools = { exe, python }
  return orionTools
}

// One JSON object from a helper script that reads its request on stdin
const runJson = (python, script, command, request, root) => new Promise((resolve) => {
  const child = track(spawn(python, ['-u', script, command], { cwd: root, windowsHide: true, env: pyEnv() }))
  let out = ''
  let stderr = ''
  child.stdout.on('data', (chunk) => { out += chunk.toString() })
  child.stderr.on('data', (chunk) => { stderr += chunk.toString() })
  child.on('error', (error) => resolve({ ok: false, error: error.message }))
  child.on('close', () => {
    const line = out.trim().split('\n').pop()
    try { resolve(JSON.parse(line)) } catch { resolve({ ok: false, error: stderr.trim().split('\n').slice(-2).join('\n') || 'no answer from the helper' }) }
  })
  child.stdin.end(request ? JSON.stringify(request) : '')
})

// Runs git in the project folder; resolves { code, out, err } and never rejects
const git = (root, args, timeoutMs = 8000) => new Promise((resolve) => {
  let out = ''
  let err = ''
  let child
  try {
    child = track(spawn('git', args, { cwd: root, windowsHide: true, env: { ...process.env, GIT_TERMINAL_PROMPT: '0' } }))
  } catch (error) {
    resolve({ code: -1, out: '', err: error.message })
    return
  }
  const timer = setTimeout(() => { try { child.kill() } catch { /* gone */ } }, timeoutMs)
  child.stdout.on('data', (chunk) => { out += chunk.toString() })
  child.stderr.on('data', (chunk) => { err += chunk.toString() })
  child.on('error', (error) => { clearTimeout(timer); resolve({ code: -1, out: '', err: error.message }) })
  child.on('close', (code) => { clearTimeout(timer); resolve({ code, out: out.trim(), err: err.trim() }) })
})

// Local repo state plus whether the GitHub remote answers (git ls-remote, no fetch)
const checkRepo = async (root) => {
  const inside = await git(root, ['rev-parse', '--is-inside-work-tree'])
  if (inside.code === -1) return { ok: false, state: 'missing', error: 'git is not installed or not on PATH.' }
  if (inside.out !== 'true') return { ok: false, state: 'error', error: 'This folder is not a git repository.' }
  const remote = await git(root, ['remote', 'get-url', 'origin'])
  if (remote.code !== 0 || !remote.out) return { ok: false, state: 'error', error: 'No origin remote is set.' }
  const [branch, commit, status, counts] = await Promise.all([
    git(root, ['rev-parse', '--abbrev-ref', 'HEAD']),
    git(root, ['log', '-1', '--format=%h %s']),
    git(root, ['status', '--porcelain']),
    git(root, ['rev-list', '--left-right', '--count', '@{upstream}...HEAD']),
  ])
  const [behind, ahead] = counts.code === 0 ? counts.out.split(/\s+/).map(Number) : [null, null]
  const repo = remote.out.replace(/^https?:\/\/github\.com\//, '').replace(/^git@github\.com:/, '').replace(/\.git$/, '')
  const info = {
    repo,
    url: remote.out,
    branch: branch.out,
    commit: commit.out,
    changes: status.out ? status.out.split(/\r?\n/).length : 0,
    ahead,
    behind,
  }
  const reach = await git(root, ['ls-remote', '--exit-code', 'origin', 'HEAD'], 15000)
  if (reach.code !== 0) return { ok: false, state: 'warn', ...info, error: reach.err.split(/\r?\n/).slice(-1)[0] || 'GitHub did not answer.' }
  return { ok: true, state: 'ok', ...info }
}

// initialize, tools/list and list_devices against `orion mcp --account`, then close it
const checkMcp = () => new Promise((resolve) => {
  const { exe } = findOrion()
  if (!exe) { resolve({ ok: false, state: 'missing', error: 'The orion command is not installed (pip install orion-bridge).' }); return }
  const child = track(spawn(exe, ['mcp', '--account'], { windowsHide: true, env: pyEnv() }))
  const pending = new Map()
  let buffer = ''
  let stderr = ''
  let finished = false
  const finish = (result) => {
    if (finished) return
    finished = true
    clearTimeout(timer)
    try { child.kill() } catch { /* gone */ }
    resolve(result)
  }
  const timer = setTimeout(() => finish({ ok: false, state: 'error', error: 'orion mcp did not answer in 25 s' }), 25000)
  child.stdout.on('data', (chunk) => {
    buffer += chunk.toString()
    let k
    while ((k = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, k).trim()
      buffer = buffer.slice(k + 1)
      if (!line) continue
      let msg
      try { msg = JSON.parse(line) } catch { continue }
      const waiter = pending.get(msg.id)
      if (waiter) { pending.delete(msg.id); waiter(msg) }
    }
  })
  child.stderr.on('data', (chunk) => { stderr += chunk.toString() })
  child.on('error', (error) => finish({ ok: false, state: 'error', error: error.message }))
  child.on('close', (code) => finish({ ok: false, state: 'error', error: stderr.trim().split('\n').slice(-2).join('\n') || `orion mcp exited with code ${code}` }))
  let seq = 0
  const call = (method, params) => new Promise((done) => {
    const id = ++seq
    pending.set(id, done)
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n')
  })
  ;(async () => {
    const init = await call('initialize', { protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 'digital-twin-modeler', version: '0.0.1' } })
    if (init.error) { finish({ ok: false, state: 'error', error: init.error.message }); return }
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) + '\n')
    const tools = await call('tools/list', {})
    const names = (tools.result?.tools || []).map((tool) => tool.name)
    const listed = await call('tools/call', { name: 'list_devices', arguments: {} })
    const text = (listed.result?.content || []).filter((item) => item.type === 'text').map((item) => item.text).join('\n')
    const lines = text.split('\n').map((line) => line.trim()).filter(Boolean)
    const problems = lines.filter((line) => line.startsWith('ORION account:'))
    const devices = lines.filter((line) => !line.startsWith('ORION account:'))
    finish({
      ok: true,
      state: problems.length ? 'warn' : 'ok',
      server: init.result?.serverInfo || null,
      tools: names,
      devices,
      problems: problems.map((line) => line.replace(/^ORION account:\s*/, '')),
      error: listed.error?.message || (listed.result?.isError ? text : undefined)
    })
  })()
})

const slug = (text) => String(text || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'experiment'

const listAiExperiments = (root) => {
  const dir = path.join(root, 'outputs', 'ai_experiments')
  if (!fs.existsSync(dir)) return []
  const rows = []
  for (const name of fs.readdirSync(dir)) {
    try { rows.push(JSON.parse(fs.readFileSync(path.join(dir, name, 'experiment.json'), 'utf8'))) } catch { /* not an experiment */ }
  }
  return rows.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))
}

const readJson = async (req) => {
  try { return JSON.parse((await readBody(req)) || '{}') } catch { return {} }
}

async function dispatchAi(route, req, res, root) {
  const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
  const post = req.method === 'POST'
  const sessionScript = path.join(root, 'apps', 'scripts', 'orion_session.py')
  const keysScript = path.join(root, 'apps', 'scripts', 'ai_keys.py')
  const { python } = findOrion()

  if (route === '/api/orion/session') { send(200, await runJson(python, sessionScript, 'status', null, root)); return true }
  if (route === '/api/orion/send-code' && post) { send(200, await runJson(python, sessionScript, 'send-code', await readJson(req), root)); return true }
  if (route === '/api/orion/verify' && post) { send(200, await runJson(python, sessionScript, 'verify', await readJson(req), root)); return true }
  if (route === '/api/orion/sign-out' && post) { send(200, await runJson(python, sessionScript, 'sign-out', null, root)); return true }
  if (route === '/api/orion/devices') { send(200, await runJson(python, sessionScript, 'devices', null, root)); return true }
  if (route === '/api/ai/mcp') { send(200, await checkMcp()); return true }
  if (route === '/api/ai/repo') { send(200, await checkRepo(root)); return true }
  if (route === '/api/ai/keys' && !post) { send(200, await runJson(python, keysScript, 'status', null, root)); return true }
  if (route === '/api/ai/keys' && post) {
    const body = await readJson(req)
    const command = body.action === 'clear' ? 'clear' : body.action === 'test' ? 'test' : 'set'
    send(200, await runJson(python, keysScript, command, { provider: body.provider, key: body.key, base_url: body.base_url }, root))
    return true
  }
  if (route === '/api/ai/experiments' && !post) { send(200, { ok: true, experiments: listAiExperiments(root) }); return true }
  if (route === '/api/ai/experiments' && post) {
    const body = await readJson(req)
    const name = String(body.name || '').trim()
    if (!name) { send(400, { ok: false, error: 'Give the experiment a name.' }); return true }
    const id = `${localStamp()}_${slug(name)}`
    const dir = path.join(root, 'outputs', 'ai_experiments', id)
    fs.mkdirSync(dir, { recursive: true })
    const definition = body.definition && typeof body.definition === 'object' && !Array.isArray(body.definition) ? body.definition : null
    const experiment = { id, name, description: String(body.description || '').trim(), status: 'draft', created_at: new Date().toISOString(), definition }
    fs.writeFileSync(path.join(dir, 'experiment.json'), JSON.stringify(experiment, null, 2))
    send(200, { ok: true, experiment })
    return true
  }
  return false
}

// ---- Agent workflows (apps/scripts/workflow.py, workflow_run.py): JSON files in <project>/workflows, runs in outputs/workflows/runs
const workflowRuns = new Map()
let workflowSeq = 0

const workflowDirs = (root) => ({
  project: path.join(currentProject() || root, 'workflows'),
  examples: path.join(root, 'examples', 'workflows')
})

const workflowSlug = (text) => String(text || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 48) || 'workflow'

// A saved workflow file by its listed name: only JSON files inside the two folders
const workflowFile = (root, source, file) => {
  const dirs = workflowDirs(root)
  const dir = source === 'examples' ? dirs.examples : dirs.project
  const base = path.basename(String(file || ''))
  if (!base.endsWith('.json') || base !== file) return null
  return path.join(dir, base)
}

const listWorkflows = (root) => {
  const dirs = workflowDirs(root)
  const rows = []
  for (const [source, dir] of Object.entries(dirs)) {
    if (!fs.existsSync(dir)) continue
    for (const file of fs.readdirSync(dir).filter((name) => name.endsWith('.json')).sort()) {
      try {
        const definition = JSON.parse(fs.readFileSync(path.join(dir, file), 'utf8'))
        rows.push({
          source,
          file,
          name: definition.name || file.replace(/\.json$/, ''),
          steps: (definition.steps || []).map((step) => step.type),
          agent: definition.agent || null,
          updated_at: fs.statSync(path.join(dir, file)).mtime.toISOString()
        })
      } catch { /* not a workflow */ }
    }
  }
  return rows
}

const listWorkflowRuns = (root) => {
  const dir = path.join(root, 'outputs', 'workflows', 'runs')
  if (!fs.existsSync(dir)) return []
  const rows = []
  for (const name of fs.readdirSync(dir)) {
    try {
      const run = JSON.parse(fs.readFileSync(path.join(dir, name, 'run.json'), 'utf8'))
      rows.push({
        id: run.id, workflow: run.workflow?.name, started_at: run.started_at, seconds: run.seconds, ok: run.ok, error: run.error,
        verdict: run.verdict, trigger: run.trigger, agent: run.agent ? { provider: run.agent.provider, model: run.agent.model, answer: run.agent.answer } : null,
        injected: run.injected, folder: path.join(dir, name)
      })
    } catch { /* not finished */ }
  }
  return rows.sort((a, b) => String(b.started_at).localeCompare(String(a.started_at)))
}

async function dispatchWorkflows(route, req, res, root, python) {
  const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
  const post = req.method === 'POST'
  const schemaScript = path.join(root, 'apps', 'scripts', 'workflow.py')

  if (route === '/api/workflows' && !post) {
    send(200, { ok: true, workflows: listWorkflows(root), folder: workflowDirs(root).project })
    return true
  }
  if (route === '/api/workflows/one') {
    const url = new URL(req.url, 'http://127.0.0.1')
    const target = workflowFile(root, url.searchParams.get('source'), url.searchParams.get('file'))
    if (!target || !fs.existsSync(target)) { send(404, { ok: false, error: 'no such workflow' }); return true }
    try { send(200, { ok: true, definition: JSON.parse(fs.readFileSync(target, 'utf8')) }) } catch (error) { send(500, { ok: false, error: error.message }) }
    return true
  }
  if (route === '/api/workflows/validate' && post) {
    const body = await readJson(req)
    send(200, await runJson(python, schemaScript, 'validate', { definition: body.definition }, root))
    return true
  }
  if (route === '/api/workflows/save' && post) {
    const body = await readJson(req)
    const definition = body.definition
    if (!definition || typeof definition !== 'object') { send(400, { ok: false, error: 'no workflow definition' }); return true }
    const check = await runJson(python, schemaScript, 'validate', { definition }, root)
    if (!check.ok) { send(200, { ok: false, errors: check.errors || [check.error] }); return true }
    const dir = workflowDirs(root).project
    fs.mkdirSync(dir, { recursive: true })
    const file = `${workflowSlug(body.file ? String(body.file).replace(/\.json$/, '') : definition.name)}.json`
    fs.writeFileSync(path.join(dir, file), `${JSON.stringify(definition, null, 2)}\n`)
    send(200, { ok: true, source: 'project', file, workflows: listWorkflows(root) })
    return true
  }
  if (route === '/api/workflows/delete' && post) {
    const body = await readJson(req)
    const target = workflowFile(root, 'project', body.file)
    if (!target) { send(400, { ok: false, error: 'not a saved workflow' }); return true }
    if (fs.existsSync(target)) fs.unlinkSync(target)
    send(200, { ok: true, workflows: listWorkflows(root) })
    return true
  }
  if (route === '/api/workflows/run' && post) {
    const body = await readJson(req)
    const target = workflowFile(root, body.source, body.file)
    if (!target || !fs.existsSync(target)) { send(404, { ok: false, error: 'save the workflow first' }); return true }
    const busy = [...workflowRuns.values()].find((run) => !run.done)
    if (busy) { send(409, { ok: false, error: 'a workflow is already running' }); return true }
    const id = String(++workflowSeq)
    const script = path.join(root, 'apps', 'scripts', 'workflow_run.py')
    // connect over MCP: the Python that has orion-bridge runs it (the shadow twin it starts uses the same one)
    let overMcp = false
    try { overMcp = (JSON.parse(fs.readFileSync(target, 'utf8')).steps || []).some((s) => s && s.type === 'connect' && s.via === 'mcp') } catch { /* the runner reports a bad file */ }
    const child = track(spawn(overMcp ? findOrion().python : python, ['-u', script, target, '--out', path.join(root, 'outputs', 'workflows', 'runs')], { cwd: root, windowsHide: true, env: pyEnv() }))
    const run = { child, lines: [], clients: new Set(), done: false, file: body.file, started_at: new Date().toISOString() }
    workflowRuns.set(id, run)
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
      setTimeout(() => workflowRuns.delete(id), 600000)
    })
    send(200, { ok: true, id })
    return true
  }
  if (route === '/api/workflows/events') {
    const url = new URL(req.url, 'http://127.0.0.1')
    const run = workflowRuns.get(url.searchParams.get('id'))
    if (!run) { send(404, { ok: false, error: 'no such workflow run' }); return true }
    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' })
    for (const line of run.lines) res.write(`data: ${line}\n\n`)
    if (run.done) { res.end(); return true }
    run.clients.add(res)
    req.on('close', () => run.clients.delete(res))
    return true
  }
  if (route === '/api/workflows/stop' && post) {
    const body = await readJson(req)
    const run = workflowRuns.get(String(body.id))
    if (!run) { send(404, { ok: false, error: 'no such workflow run' }); return true }
    if (!run.done) { try { run.child.stdin.write('{"cmd": "stop"}\n') } catch { /* gone */ } }
    send(200, { ok: true })
    return true
  }
  if (route === '/api/workflows/active') {
    const active = [...workflowRuns.entries()].find(([, run]) => !run.done)
    send(200, { ok: true, id: active ? active[0] : null, file: active ? active[1].file : null, started_at: active ? active[1].started_at : null })
    return true
  }
  if (route === '/api/workflows/runs') {
    send(200, { ok: true, runs: listWorkflowRuns(root) })
    return true
  }
  return false
}

// ---- Agent skeletons (apps/scripts/agent_skeleton.py): <project>/agents/<id>.json, then examples/agents
const agentDirs = (root) => ({
  project: path.join(currentProject() || root, 'agents'),
  examples: path.join(root, 'examples', 'agents')
})
const AGENT_ID = /^[a-z0-9][a-z0-9_-]{0,47}$/

async function dispatchAgents(route, req, res, root, python) {
  const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
  const post = req.method === 'POST'
  const script = path.join(root, 'apps', 'scripts', 'agent_skeleton.py')

  if (route === '/api/agents' && !post) {
    send(200, await runJson(python, script, 'list', null, root))
    return true
  }
  if (route === '/api/agents/one') {
    const id = new URL(req.url, 'http://127.0.0.1').searchParams.get('id') || ''
    if (!AGENT_ID.test(id)) { send(400, { ok: false, error: 'not an agent id' }); return true }
    for (const [source, dir] of Object.entries(agentDirs(root))) {
      const file = path.join(dir, `${id}.json`)
      if (!fs.existsSync(file)) continue
      try { send(200, { ok: true, id, source, agent: JSON.parse(fs.readFileSync(file, 'utf8')) }) } catch (error) { send(500, { ok: false, error: error.message }) }
      return true
    }
    send(404, { ok: false, error: 'no such agent' })
    return true
  }
  if (route === '/api/agents/knowledge' && post) {
    const body = await readJson(req)
    send(200, await runJson(python, script, 'knowledge', { folder: body.folder }, root))
    return true
  }
  if (route === '/api/agents/save' && post) {
    const body = await readJson(req)
    const id = String(body.id || '')
    if (!AGENT_ID.test(id)) { send(200, { ok: false, errors: ['id: lowercase letters, digits, _ or -, up to 48'] }); return true }
    const check = await runJson(python, script, 'validate', { agent: body.agent }, root)
    if (!check.ok) { send(200, { ok: false, errors: check.errors || [check.error] }); return true }
    const dir = agentDirs(root).project
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(path.join(dir, `${id}.json`), `${JSON.stringify(body.agent, null, 2)}\n`)
    send(200, { ok: true, id, source: 'project', ...(await runJson(python, script, 'list', null, root)) })
    return true
  }
  if (route === '/api/agents/delete' && post) {
    const body = await readJson(req)
    const id = String(body.id || '')
    if (!AGENT_ID.test(id)) { send(400, { ok: false, error: 'not an agent id' }); return true }
    const file = path.join(agentDirs(root).project, `${id}.json`)
    if (fs.existsSync(file)) fs.unlinkSync(file)
    send(200, await runJson(python, script, 'list', null, root))
    return true
  }
  return false
}

// Fault clips (twin/video.py, written by the shadow into outputs/failures/<run>/fault_<id>_<kind>/): their index, their
// frames for the clip player of the Webcam view, and the folder opened in the file manager. Only folders under
// outputs/ that hold a fault.json are served.
const CLIP_COLUMNS = ['t_s', 'fault', 'diameter_mm', 'fiber_diameter_mm_twin', 'fiber_diameter_mm_sync', 'ig_mm_latest',
  'temperature_filtered_C', 'temperature_filtered_C_twin', 'spooler_rpm', 'spooler_rpm_twin', 'fan_duty_pct']

const clipFolder = (root, folder) => {
  if (!folder) return null
  const outputs = path.resolve(root, 'outputs')
  const target = path.resolve(String(folder))
  const fold = (p) => (process.platform === 'win32' ? p.toLowerCase() : p)
  if (!fold(target).startsWith(fold(outputs + path.sep)) || !fs.existsSync(path.join(target, 'fault.json'))) return null
  return target
}

const parseCsv = (text) => {
  const rows = []
  let row = [], field = '', quoted = false
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++ } else if (c === '"') quoted = false
      else field += c
    } else if (c === '"') quoted = true
    else if (c === ',') { row.push(field); field = '' }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++
      row.push(field); field = ''
      if (row.length > 1 || row[0] !== '') rows.push(row)
      row = []
    } else field += c
  }
  if (field !== '' || row.length) { row.push(field); rows.push(row) }
  const [head = [], ...body] = rows
  return body.map((cells) => Object.fromEntries(head.map((name, k) => [name, cells[k] ?? ''])))
}

const clipFrames = (dir) => {
  const index = path.join(dir, 'frames.csv')
  if (!fs.existsSync(index)) return []
  return parseCsv(fs.readFileSync(index, 'utf8')).map((r) => ({ t: Number(r.t_s), file: r.file })).filter((f) => Number.isFinite(f.t) && f.file)
}

const clipIndex = (dir) => {
  const read = (name) => { try { return JSON.parse(fs.readFileSync(path.join(dir, name), 'utf8')) } catch { return null } }
  let rows = []
  if (fs.existsSync(path.join(dir, 'rows.csv'))) {
    rows = parseCsv(fs.readFileSync(path.join(dir, 'rows.csv'), 'utf8')).map((r) => {
      const out = {}
      for (const name of CLIP_COLUMNS) if (name in r && r[name] !== '') out[name] = name === 'fault' ? r[name] : Number(r[name])
      return out
    }).filter((r) => Number.isFinite(r.t_s))
  }
  return { ok: true, folder: dir, fault: read('fault.json'), failure: read('failure.json'), rows,
    cams: { microscope: clipFrames(dir), webcam: clipFrames(path.join(dir, 'webcam')) } }
}

// One file per clip for the database (src/clipUpload.js): 4 bytes big-endian header length, the header JSON (fault.json,
// failure.json, report.md, rows.csv and per camera [{n, t, offset, length}] into the data), then the JPEGs back to back.
// video.mp4 stays local: the frames are the video and play in the clip player.
const clipBundle = (dir) => {
  const read = (name) => (fs.existsSync(path.join(dir, name)) ? fs.readFileSync(path.join(dir, name), 'utf8') : null)
  const parts = []
  let offset = 0
  const cams = {}
  for (const [cam, sub] of [['microscope', ''], ['webcam', 'webcam']]) {
    const index = path.join(dir, sub, 'frames.csv')
    if (!fs.existsSync(index)) continue
    cams[cam] = []
    for (const r of parseCsv(fs.readFileSync(index, 'utf8'))) {
      const file = path.join(dir, sub, ...String(r.file).split('/'))
      if (!/^frames\/\d+\.jpg$/.test(r.file) || !fs.existsSync(file)) continue
      const jpeg = fs.readFileSync(file)
      cams[cam].push({ n: Number(r.n), t: Number(r.t_s), t_epoch: Number(r.t_epoch), w: Number(r.w), h: Number(r.h), offset, length: jpeg.length })
      parts.push(jpeg)
      offset += jpeg.length
    }
  }
  const header = Buffer.from(JSON.stringify({
    format: 'fred-clip', version: 1, fault: JSON.parse(read('fault.json') || 'null'), failure: JSON.parse(read('failure.json') || 'null'),
    report_md: read('report.md'), rows_csv: read('rows.csv'), cams,
  }), 'utf8')
  const size = Buffer.alloc(4)
  size.writeUInt32BE(header.length)
  return Buffer.concat([size, header, ...parts])
}

const clipFoldersOf = (root, runFileName) => {
  const base = path.basename(String(runFileName || '')).replace(/\.csv$/, '')
  if (!/^shadow_\d{8}_\d{6}(_\d+)?$/.test(base)) return []
  const dir = path.join(root, 'outputs', 'failures', base)
  if (!fs.existsSync(dir)) return []
  return fs.readdirSync(dir).filter((name) => fs.existsSync(path.join(dir, name, 'fault.json'))).sort().map((name) => path.join(dir, name))
}

const openFolder = (dir) => {
  const [cmd, args] = process.platform === 'win32' ? ['explorer.exe', [dir]] : process.platform === 'darwin' ? ['open', [dir]] : ['xdg-open', [dir]]
  spawn(cmd, args, { detached: true, stdio: 'ignore' }).on('error', () => {}).unref()
}

function dispatchClips(route, url, req, res, root) {
  const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
  if (route === '/api/clips/index') {
    const dir = clipFolder(root, url.searchParams.get('folder'))
    if (!dir) { send(404, { ok: false, error: 'not a fault clip folder' }); return true }
    send(200, clipIndex(dir))
    return true
  }
  if (route === '/api/clips/of-run') {
    const folders = clipFoldersOf(root, url.searchParams.get('file'))
    send(200, { ok: true, clips: folders.map((dir) => ({ folder: dir, name: path.basename(dir) })) })
    return true
  }
  if (route === '/api/clips/bundle') {
    const dir = clipFolder(root, url.searchParams.get('folder'))
    if (!dir) { send(404, { ok: false, error: 'not a fault clip folder' }); return true }
    res.setHeader('Content-Type', 'application/octet-stream')
    res.end(clipBundle(dir))
    return true
  }
  if (route === '/api/clips/frame') {
    const dir = clipFolder(root, url.searchParams.get('folder'))
    const file = String(url.searchParams.get('file') || '')
    const cam = url.searchParams.get('cam') === 'webcam' ? 'webcam' : ''
    const target = dir && /^frames\/\d+\.jpg$/.test(file) ? path.join(dir, cam, ...file.split('/')) : null
    if (!target || !fs.existsSync(target)) { send(404, { ok: false, error: 'no such frame' }); return true }
    res.setHeader('Content-Type', 'image/jpeg')
    res.setHeader('Cache-Control', 'max-age=3600')
    res.end(fs.readFileSync(target))
    return true
  }
  if (route === '/api/clips/open' && req.method === 'POST') {
    readJson(req).then((body) => {
      const dir = clipFolder(root, body.folder)
      if (!dir) { send(404, { ok: false, error: 'not a fault clip folder' }); return }
      openFolder(dir)
      send(200, { ok: true })
    }).catch((error) => fail(res, error))
    return true
  }
  return false
}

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
  rootDir = root
  const liveScript = path.join(root, 'apps', 'scripts', 'live_twin.py')
  const route = url.pathname
  res.setHeader('Content-Type', 'application/json')

  if ((route.startsWith('/api/orion/') || route.startsWith('/api/ai/')) && (await dispatchAi(route, req, res, root))) return
  if (route.startsWith('/api/workflows') && (await dispatchWorkflows(route, req, res, root, python))) return
  if (route.startsWith('/api/agents') && (await dispatchAgents(route, req, res, root, python))) return
  if (route.startsWith('/api/clips/') && dispatchClips(route, url, req, res, root)) return

  // Variable map of the twin (Modelation view), built from the current code on every request
  // Model version (twin/versions.json); registers a new one if the twin code changed
  if (route === '/api/twin/version') {
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify(await runJson(python, path.join(root, 'apps', 'scripts', 'twin_version.py'), 'status', null, root)))
    return
  }
  // Fault list: Supabase table "faults" when configured, else twin/faults/catalog.py; also refreshes outputs/faults.json
  if (route === '/api/faults') {
    res.end(JSON.stringify(await runJson(python, path.join(root, 'apps', 'scripts', 'faults_table.py'), 'json', null, root)))
    return
  }
  if (route === '/api/twin/map') {
    const script = path.join(root, 'apps', 'scripts', 'twin_map.py')
    const child = track(spawn(python, ['-u', script, '--stdout'], { cwd: root, windowsHide: true, env: pyEnv() }))
    const out = []
    let stderr = ''
    child.stdout.on('data', (chunk) => out.push(chunk))
    child.stderr.on('data', (chunk) => { stderr += chunk.toString() })
    child.on('error', (error) => fail(res, error))
    child.on('close', (code) => {
      if (code !== 0) {
        fail(res, new Error(`the map script exited with code ${code}`), stderr.trim().split('\n').slice(-3).join('\n'))
        return
      }
      res.setHeader('Content-Type', 'text/html; charset=utf-8')
      res.end(Buffer.concat(out))
    })
    return
  }

  // Code editor of the Modelation view: twin/graph.py only. Saving writes code that Python runs, so only the app's own
  // page may call it: local host name, same origin and a header another site cannot send without a preflight.
  if (route === '/api/twin/code') {
    const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
    const host = String(req.headers.host || '')
    const origin = req.headers.origin
    if (!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host) || (origin && origin !== `http://${host}`) || req.headers['x-twin-editor'] !== '1') {
      send(403, { ok: false, error: 'only the app can use the code editor' })
      return
    }
    const script = path.join(root, 'apps', 'scripts', 'twin_code.py')
    const asked = url.searchParams.get('file')
    const file = ['charts', 'charts_app'].includes(asked) ? asked : 'graph'
    if (req.method === 'POST') send(200, await runJson(python, script, 'save', { ...(await readJson(req)), file }, root))
    else send(200, await runJson(python, script, 'read', { file }, root))
    return
  }

  // Project folder the app works on: GET where it is, POST { path } to open another ('' = the app's own twin)
  if (route === '/api/project') {
    const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
    const describe = () => {
      const folder = currentProject() || root
      return { ok: true, path: folder, name: path.basename(folder), display: projectName(), repo: projectRepo(folder), own: !currentProject(), settings: PROJECT_SETTINGS }
    }
    if (req.method !== 'POST') { send(200, describe()); return }
    const host = String(req.headers.host || '')
    const origin = req.headers.origin
    if (!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host) || (origin && origin !== `http://${host}`) || req.headers['x-twin-editor'] !== '1') {
      send(403, { ok: false, error: 'only the app can change the project' })
      return
    }
    const body = await readJson(req)
    // { display } renames the current project, { path } opens another
    if (typeof body.display === 'string') {
      try { setProjectName(body.display.trim().slice(0, 80)) } catch (error) { send(200, { ok: false, error: error.message }); return }
      send(200, describe())
      return
    }
    const asked = String(body.path || '').trim().replace(/^"(.*)"$/, '$1')
    const problem = asked ? projectProblem(asked) : ''
    if (problem) { send(200, { ok: false, error: problem }); return }
    try { setProject(asked) } catch (error) { send(200, { ok: false, error: error.message }); return }
    send(200, describe())
    return
  }

  // Database of the open project: GET { url, key } ('' when none is saved), POST { project, key } to connect,
  // POST {} to disconnect. The key is the publishable (anon) key the page uses anyway.
  if (route === '/api/database') {
    const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
    const describe = () => ({ ok: true, ...(projectDatabase() || { url: '', key: '' }) })
    if (req.method !== 'POST') { send(200, describe()); return }
    const host = String(req.headers.host || '')
    const origin = req.headers.origin
    if (!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host) || (origin && origin !== `http://${host}`) || req.headers['x-twin-editor'] !== '1') {
      send(403, { ok: false, error: 'only the app can change the database' })
      return
    }
    const body = await readJson(req)
    const given = String(body.project || '').trim()
    const key = String(body.key || '').trim()
    if (!given && !key) {
      try { setProjectDatabase(null) } catch (error) { send(200, { ok: false, error: error.message }); return }
      send(200, describe())
      return
    }
    const url = databaseUrl(given)
    if (!url) { send(200, { ok: false, error: 'Give the project id (Project Settings → General in Supabase) or its URL, e.g. https://abcd.supabase.co' }); return }
    if (!key) { send(200, { ok: false, error: 'Give the publishable key (Project Settings → API Keys in Supabase)' }); return }
    try { setProjectDatabase({ url, key }) } catch (error) { send(200, { ok: false, error: error.message }); return }
    send(200, describe())
    return
  }

  // Saved versions of the twin code (git commits of the project): list, save and restore. Same guard as the code editor.
  if (route === '/api/twin/versions') {
    const send = (status, body) => { res.statusCode = status; res.end(JSON.stringify(body)) }
    const script = path.join(root, 'apps', 'scripts', 'twin_versions.py')
    if (req.method !== 'POST') { send(200, await runJson(python, script, 'status', null, root)); return }
    const host = String(req.headers.host || '')
    const origin = req.headers.origin
    if (!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host) || (origin && origin !== `http://${host}`) || req.headers['x-twin-editor'] !== '1') {
      send(403, { ok: false, error: 'only the app can save or restore versions' })
      return
    }
    const body = await readJson(req)
    send(200, await runJson(python, script, body.action === 'restore' ? 'restore' : 'save', body, root))
    return
  }

  // Dashboard of the Digital Twin panel, built from twin/charts on every request
  if (route === '/api/twin/charts') {
    const script = path.join(root, 'apps', 'scripts', 'twin_charts.py')
    res.end(JSON.stringify(await runJson(python, script, 'json', { machine: url.searchParams.get('machine') || 'mit' }, root)))
    return
  }

  // Names the code editors offer after an @: columns of the machine and of the twin, blocks and signals of the graph
  if (route === '/api/twin/symbols') {
    const script = path.join(root, 'apps', 'scripts', 'twin_symbols.py')
    const request = { file: url.searchParams.get('file') || 'graph', machine: url.searchParams.get('machine') || 'mit' }
    res.end(JSON.stringify(await runJson(python, script, 'json', request, root)))
    return
  }

  if (route === '/api/live/start') {
    if (req.method !== 'POST') { res.statusCode = 405; res.end(); return }
    const body = await readBody(req)
    let request = {}
    try { request = JSON.parse(body || '{}') } catch { request = {} }
    if (request.kind === 'fred' && !request.host && !request.replay && !request.saiph) {
      res.statusCode = 400
      res.end(JSON.stringify({ ok: false, error: 'type the IP of the FrED (Raspberry Pi) or the path of a session CSV' }))
      return
    }
    const id = String(++liveSeq)
    let file = null
    if (request.kind === 'fred') {
      file = `shadow_${localStamp()}.csv`
      if (fs.existsSync(path.join(root, 'outputs', file))) file = `shadow_${localStamp()}_${id}.csv`
    }
    const args = request.kind === 'fred' ? fredArgs(root, request, file) : ['-u', liveScript]
    // over MCP the rows come through ORION: the Python that has orion-bridge runs the twin
    const child = track(spawn(request.saiph ? findOrion().python : python, args, { cwd: root, windowsHide: true, env: pyEnv() }))
    const run = { child, lines: [], frames: {}, clients: new Set(), done: false, file }
    live.set(id, run)
    let buffer = ''
    child.stdout.on('data', (chunk) => {
      buffer += chunk.toString()
      let k
      while ((k = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, k).trim()
        buffer = buffer.slice(k + 1)
        if (!line) continue
        // camera frames are not kept for clients that join later: only the newest one of each camera is
        if (line.startsWith('{"frame"')) run.frames[/"cam": ?"webcam"/.test(line.slice(0, 40)) ? 'webcam' : 'microscope'] = line
        else run.lines.push(line)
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
    res.end(JSON.stringify({ ok: true, id, file }))
    return
  }

  // FrED runs still in outputs/ (not saved nor discarded, e.g. the app closed mid-run), newest first, not being written
  if (route === '/api/live/unsaved') {
    const dir = path.join(root, 'outputs')
    const writing = new Set([...live.values()].filter((run) => !run.done).map((run) => run.file))
    const runs = (fs.existsSync(dir) ? fs.readdirSync(dir) : []).filter((name) => runFile(root, name) && !writing.has(name)).map((name) => {
      const stat = fs.statSync(path.join(dir, name))
      return { file: name, bytes: stat.size, modified: stat.mtime.toISOString(), clips: clipFoldersOf(root, name).length }
    }).sort((a, b) => b.modified.localeCompare(a.modified))
    res.end(JSON.stringify({ ok: true, runs }))
    return
  }

  if (route === '/api/live/file') {
    const target = runFile(root, url.searchParams.get('name'))
    if (!target) { res.statusCode = 400; res.end(JSON.stringify({ ok: false, error: 'not a twin run file' })); return }
    if (!(await writerDone(path.basename(target)))) { res.statusCode = 409; res.end(JSON.stringify({ ok: false, error: 'the twin is still writing the file' })); return }
    if (!fs.existsSync(target)) { res.statusCode = 404; res.end(JSON.stringify({ ok: false, error: 'the run file is not there (nothing was recorded?)' })); return }
    res.setHeader('Content-Type', 'text/csv; charset=utf-8')
    res.end(fs.readFileSync(target, 'utf8'))
    return
  }

  if (route === '/api/live/delete') {
    if (req.method !== 'POST') { res.statusCode = 405; res.end(); return }
    let name
    try {
      name = JSON.parse((await readBody(req)) || '{}').name
    } catch (error) {
      fail(res, error)
      return
    }
    const target = runFile(root, name)
    if (!target) { res.statusCode = 400; res.end(JSON.stringify({ ok: false, error: 'not a twin run file' })); return }
    await writerDone(path.basename(target))
    if (fs.existsSync(target)) fs.unlinkSync(target)
    res.end(JSON.stringify({ ok: true }))
    return
  }

  if (route === '/api/live/events') {
    const id = url.searchParams.get('id')
    const run = live.get(id)
    if (!run) { res.statusCode = 404; res.end(JSON.stringify({ ok: false, error: 'no such live run' })); return }
    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' })
    for (const line of run.lines) res.write(`data: ${line}\n\n`)
    for (const line of Object.values(run.frames || {})) res.write(`data: ${line}\n\n`)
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
