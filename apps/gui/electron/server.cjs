const fs = require('fs')
const http = require('http')
const path = require('path')
const { handleApi } = require('./api.cjs')

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.map': 'application/json'
}

function serveStatic(req, res, staticDir) {
  const url = new URL(req.url, 'http://127.0.0.1')
  let rel = decodeURIComponent(url.pathname)
  if (rel.endsWith('/')) rel += 'index.html'
  if (rel === '/') rel = '/index.html'
  const root = path.resolve(staticDir)
  const file = path.resolve(root, '.' + rel)
  if (file !== root && !file.startsWith(root + path.sep)) {
    res.statusCode = 403
    res.end('forbidden')
    return
  }
  fs.readFile(file, (error, data) => {
    if (error) {
      res.statusCode = 404
      res.setHeader('Content-Type', 'text/plain; charset=utf-8')
      res.end('not found')
      return
    }
    res.setHeader('Content-Type', MIME[path.extname(file).toLowerCase()] || 'application/octet-stream')
    res.end(data)
  })
}

function startServer({ root, python, staticDir, port = 0 }) {
  const options = { root, python }
  const server = http.createServer((req, res) => {
    if (handleApi(req, res, options)) return
    serveStatic(req, res, staticDir)
  })
  return new Promise((resolve, reject) => {
    server.once('error', reject)
    server.listen(port, '127.0.0.1', () => resolve(server))
  })
}

module.exports = { startServer }
