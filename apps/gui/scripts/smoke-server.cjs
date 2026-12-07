const http = require('http')
const path = require('path')
const { startServer } = require('../electron/server.cjs')
const { killAll } = require('../electron/api.cjs')

const gui = path.join(__dirname, '..')
const root = path.join(gui, 'build', 'backend')
const python = path.join(gui, 'build', 'python', 'python.exe')
const staticDir = path.join(gui, 'dist')

const request = (port, method, pathname, json) => new Promise((resolve, reject) => {
  const body = json === undefined ? null : JSON.stringify(json)
  const req = http.request({
    hostname: '127.0.0.1',
    port,
    path: pathname,
    method,
    headers: body ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) } : {}
  }, (res) => {
    const chunks = []
    res.on('data', (chunk) => chunks.push(chunk))
    res.on('end', () => resolve({ status: res.statusCode, body: Buffer.concat(chunks).toString('utf8') }))
  })
  req.on('error', reject)
  if (body) req.write(body)
  req.end()
})

async function main() {
  const server = await startServer({ root, python, staticDir })
  const { port } = server.address()
  try {
    const page = await request(port, 'GET', '/')
    if (page.status !== 200 || !page.body.includes('Digital Twin')) {
      throw new Error(`index failed (${page.status})`)
    }
    const start = await request(port, 'POST', '/api/live/start', {
      cmd: 'start',
      model: 'twin',
      machine: 'mit',
      t_end: 2,
      seed: 1,
      speed: 50,
      schedule: [{ t: 0, set: { temperature_setpoint: 93, heater_mode: 'closed', label: 'start' } }]
    })
    const { id } = JSON.parse(start.body)
    if (start.status !== 200 || !id) throw new Error(`live start failed: ${start.body.slice(0, 800)}`)
    const events = await request(port, 'GET', `/api/live/events?id=${id}`)
    const rows = events.body.split('\n').filter((line) => line.startsWith('data: ') && line.includes('"row"')).length
    if (!rows) throw new Error(`live twin streamed no rows: ${events.body.slice(-800)}`)
    console.log(`smoke ok: live twin streamed ${rows} rows`)
  } finally {
    killAll()
    server.close()
  }
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
