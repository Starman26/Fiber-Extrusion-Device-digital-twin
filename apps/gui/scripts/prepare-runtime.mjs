import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { Readable } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { createWriteStream } from 'node:fs'
import { fileURLToPath } from 'node:url'

const guiDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const project = path.resolve(guiDir, '..', '..')
const buildDir = path.join(guiDir, 'build')
const backend = path.join(buildDir, 'backend')
const pyDir = path.join(buildDir, 'python')
const pythonExe = path.join(pyDir, 'python.exe')

const PY_VERSION = '3.12.10'
const PY_URL = `https://www.python.org/ftp/python/${PY_VERSION}/python-${PY_VERSION}-embed-amd64.zip`
const GET_PIP = 'https://bootstrap.pypa.io/get-pip.py'

// live_twin.py imports simulate_json.py and replay_json.py. twin_map.py (Modelation view) renders its template and
// cites shadow_twin.py and apps/device/data_retrieval.py. Every script api.cjs runs imports twin_project.py.
const SCRIPTS = [
  'twin_project.py', 'live_twin.py', 'simulate_json.py', 'replay_json.py', 'shadow_twin.py', 'twin_map.py', 'twin_map_docs.py',
  'twin_map_template.html', 'twin_code.py', 'twin_charts.py', 'twin_symbols.py', 'twin_version.py', 'twin_versions.py',
  'ai_keys.py', 'orion_session.py',
  'cloud.py', 'faults_table.py', 'workflow.py', 'llm.py', 'workflow_run.py'
]

function copyPyTree(src, dest) {
  fs.mkdirSync(dest, { recursive: true })
  for (const ent of fs.readdirSync(src, { withFileTypes: true })) {
    if (ent.name === '__pycache__' || ent.name === '.pytest_cache') continue
    const from = path.join(src, ent.name)
    const to = path.join(dest, ent.name)
    if (ent.isDirectory()) copyPyTree(from, to)
    else if (ent.name.endsWith('.py')) fs.copyFileSync(from, to)
  }
}

function stageBackend() {
  fs.rmSync(backend, { recursive: true, force: true })
  copyPyTree(path.join(project, 'twin'), path.join(backend, 'twin'))
  // model version history (twin/versioning.py) and the machine contract (twin/contract.py)
  fs.copyFileSync(path.join(project, 'twin', 'versions.json'), path.join(backend, 'twin', 'versions.json'))
  fs.copyFileSync(path.join(project, 'twin', 'contract.json'), path.join(backend, 'twin', 'contract.json'))
  copyPyTree(path.join(project, 'digital_twin_modeler'), path.join(backend, 'digital_twin_modeler'))
  const scriptsDest = path.join(backend, 'apps', 'scripts')
  fs.mkdirSync(scriptsDest, { recursive: true })
  for (const name of SCRIPTS) {
    fs.copyFileSync(path.join(project, 'apps', 'scripts', name), path.join(scriptsDest, name))
  }
  const deviceDest = path.join(backend, 'apps', 'device')
  fs.mkdirSync(deviceDest, { recursive: true })
  fs.copyFileSync(path.join(project, 'apps', 'device', 'data_retrieval.py'), path.join(deviceDest, 'data_retrieval.py'))
  const validationDest = path.join(backend, 'validation')
  fs.mkdirSync(validationDest, { recursive: true })
  fs.copyFileSync(path.join(project, 'validation', 'real_data.py'), path.join(validationDest, 'real_data.py'))
  console.log('staged backend at', backend)
}

async function download(url, dest) {
  console.log('downloading', url)
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${url} returned ${response.status}`)
  await pipeline(Readable.fromWeb(response.body), createWriteStream(dest))
}

const pyEnv = { ...process.env, PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1' }

function pythonReady() {
  if (!fs.existsSync(pythonExe)) return false
  try {
    execFileSync(pythonExe, ['-c', 'import numpy, pandas, dateutil, langchain_core, langchain_anthropic, langchain_openai, langchain_google_genai'], { stdio: 'ignore', env: pyEnv })
    return true
  } catch {
    return false
  }
}

async function ensurePython() {
  if (pythonReady()) {
    console.log('bundled Python is ready')
    return
  }
  fs.rmSync(pyDir, { recursive: true, force: true })
  fs.mkdirSync(pyDir, { recursive: true })
  const zip = path.join(buildDir, `python-${PY_VERSION}-embed-amd64.zip`)
  await download(PY_URL, zip)
  execFileSync('tar', ['-xf', zip, '-C', pyDir], { stdio: 'inherit' })
  fs.writeFileSync(
    path.join(pyDir, 'python312._pth'),
    'python312.zip\n.\nLib\\site-packages\nimport site\n',
    'utf8'
  )
  const getPip = path.join(pyDir, 'get-pip.py')
  await download(GET_PIP, getPip)
  execFileSync(pythonExe, [getPip, '--no-warn-script-location'], { cwd: pyDir, stdio: 'inherit', env: pyEnv })
  execFileSync(pythonExe, ['-m', 'pip', 'install', '--ignore-installed', '--no-warn-script-location', 'numpy==2.2.6', 'pandas==2.3.3',
    'langchain-core==1.6.1', 'langchain-anthropic==1.7.1', 'langchain-openai==1.6.0', 'langchain-google-genai==4.4.0'], {
    cwd: pyDir,
    stdio: 'inherit',
    env: pyEnv
  })
  if (!pythonReady()) throw new Error('bundled Python cannot import numpy and pandas')
  console.log('bundled Python installed')
}

stageBackend()
await ensurePython()
