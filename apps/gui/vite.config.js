import fs from 'node:fs'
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
const python = process.env.PYTHON || [bundledPython, venvPython].find((p) => fs.existsSync(p)) || 'python'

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
