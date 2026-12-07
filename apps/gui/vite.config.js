import fs from 'node:fs'
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const require = createRequire(import.meta.url)
const { attachApi } = require('./electron/api.cjs')

const here = fileURLToPath(new URL('.', import.meta.url))
const ROOT = path.resolve(here, '../..')
const bundledPython = path.resolve(here, 'build/python/python.exe')
// The repository's own virtual environment (README, Install), so the app finds numpy and pandas without activating it
const venvPython = path.join(ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
// The first Python that can import numpy and pandas: $PYTHON, the bundled one (npm run dist), .venv, then the one on PATH.
// A Python without them makes the charts, the map and the twin fail with "No module named numpy".
const hasPackages = (exe) => {
  try {
    execFileSync(exe, ['-c', 'import numpy, pandas'], { stdio: 'ignore', timeout: 20000, windowsHide: true, env: { ...process.env, PYTHONNOUSERSITE: '1' } })
    return true
  } catch { return false }
}
const candidates = [process.env.PYTHON, bundledPython, venvPython].filter((p) => p && fs.existsSync(p))
  .concat(process.platform === 'win32' ? ['python', 'py'] : ['python3', 'python'])
const python = candidates.find(hasPackages) || candidates[0]
if (!hasPackages(python)) {
  console.warn(`\n[digital-twin-modeler] No Python with numpy and pandas found (tried ${candidates.join(', ')}).\n` +
    `  Install them in the repository: python -m venv .venv && .venv\\Scripts\\pip install -r requirements.txt\n` +
    `  or set PYTHON to a Python that has them.\n`)
} else {
  console.log(`[digital-twin-modeler] Python: ${python}`)
}

export default defineConfig({
  plugins: [
    react(),
    {
      name: 'model-api',
      configureServer(server) {
        attachApi(server.middlewares, { root: ROOT, python })
      },
      // vite preview (built app in the browser) needs the same API to run the twin
      configurePreviewServer(server) {
        attachApi(server.middlewares, { root: ROOT, python })
      }
    }
  ],
  server: {
    host: '127.0.0.1',
    port: 5199,
    strictPort: true
  },
  preview: {
    host: '127.0.0.1',
    port: 4199,
    strictPort: true
  }
})
