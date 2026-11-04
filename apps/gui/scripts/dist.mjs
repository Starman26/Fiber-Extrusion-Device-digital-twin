import { execSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const guiDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const env = { ...process.env, CSC_IDENTITY_AUTO_DISCOVERY: 'false' }
// A short path outside the project. Windows otherwise locks or rejects the rename
// while unpacking Electron inside this long workspace path.
const out = path.join(os.tmpdir(), 'DigitalTwinModeler-build')

const run = (command) => {
  execSync(command, { cwd: guiDir, stdio: 'inherit', env })
}

run('npx vite build')
run('node scripts/prepare-runtime.mjs')
run('node scripts/smoke-server.cjs')
fs.rmSync(out, { recursive: true, force: true })
run(`npx electron-builder --win nsis --config.directories.output="${out}"`)

const setup = path.join(out, 'DigitalTwinModeler-Setup.exe')
const release = path.join(guiDir, 'release')
fs.mkdirSync(release, { recursive: true })
fs.copyFileSync(setup, path.join(release, 'DigitalTwinModeler-Setup.exe'))
fs.copyFileSync(setup, path.resolve(guiDir, '..', '..', '..', '..', 'DigitalTwinModeler-Setup.exe'))
console.log('installer:', path.join(release, 'DigitalTwinModeler-Setup.exe'))
