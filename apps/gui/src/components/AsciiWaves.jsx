import { useEffect, useRef } from 'react'

// Faint ASCII blobs drifting behind the welcome heading: a metaball field
// with a little wobble so the shapes merge, split and change outline.
// Text only, ~12 fps.
const RAMP = ' .·:-=+*#'
const CELL_W = 7.2 // px per character at 12px monospace
const CELL_H = 13
const ASPECT = CELL_W / CELL_H // keeps blobs round instead of stretched
const FPS = 12

// Each blob wanders on its own slow Lissajous path (units: fraction of the area), kept to the corners and the
// sides so the heading in the middle stays clear
const BLOBS = [
  { x: 0.06, y: 0.15, ax: 0.05, ay: 0.10, fx: 0.11, fy: 0.17, p: 0.0, r: 0.15 }, // top left
  { x: 0.04, y: 0.75, ax: 0.04, ay: 0.14, fx: 0.09, fy: 0.13, p: 1.7, r: 0.13 }, // left side
  { x: 0.20, y: 0.05, ax: 0.08, ay: 0.05, fx: 0.07, fy: 0.15, p: 3.1, r: 0.11 }, // top, left of centre
  { x: 0.94, y: 0.12, ax: 0.05, ay: 0.10, fx: 0.12, fy: 0.08, p: 4.4, r: 0.16 }, // top right
  { x: 0.96, y: 0.72, ax: 0.04, ay: 0.14, fx: 0.10, fy: 0.19, p: 5.6, r: 0.13 }, // right side
  { x: 0.80, y: 0.05, ax: 0.08, ay: 0.05, fx: 0.05, fy: 0.11, p: 2.4, r: 0.11 }, // top, right of centre
]

// 0 in an ellipse around the middle of the area, rising to 1 towards the edges
function edgeWeight(nx, ny) {
  const d = Math.hypot((nx - 0.5) / 0.36, (ny - 0.62) / 0.55)
  const s = Math.min(1, Math.max(0, (d - 0.75) / 0.6))
  return s * s * (3 - 2 * s)
}

function frame(cols, rows, t) {
  const w = cols * ASPECT // field width in row units, so distances are isotropic
  const centers = BLOBS.map((b) => ({
    x: (b.x + b.ax * Math.sin(t * b.fx * 2 + b.p)) * w,
    y: (b.y + b.ay * Math.cos(t * b.fy * 2 + b.p * 1.3)) * rows,
    // radius breathes a little
    r2: ((b.r * (1 + 0.25 * Math.sin(t * 0.4 + b.p))) * Math.max(rows, w * 0.45)) ** 2,
  }))
  const lines = new Array(rows)
  for (let y = 0; y < rows; y += 1) {
    let line = ''
    for (let x = 0; x < cols; x += 1) {
      const fx = x * ASPECT
      let v = 0
      for (const c of centers) {
        const dx = fx - c.x
        const dy = y - c.y
        v += c.r2 / (dx * dx + dy * dy + 1)
      }
      // ragged, shifting edges
      v *= 1 + 0.18 * Math.sin(fx * 0.35 + t * 1.1) * Math.cos(y * 0.5 - t * 0.8)
      v *= edgeWeight(x / cols, y / rows)
      const i = Math.floor((v - 0.35) * 4.2)
      line += i <= 0 ? ' ' : RAMP[Math.min(RAMP.length - 1, i)]
    }
    lines[y] = line
  }
  return lines.join('\n')
}

export default function AsciiWaves() {
  const ref = useRef(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return undefined
    let cols = 0
    let rows = 0
    let raf = 0
    let last = 0
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

    const measure = () => {
      cols = Math.ceil(el.clientWidth / CELL_W) + 1
      rows = Math.ceil(el.clientHeight / CELL_H) + 1
      el.textContent = frame(cols, rows, performance.now() / 1000)
    }
    const tick = (now) => {
      raf = requestAnimationFrame(tick)
      if (now - last < 1000 / FPS) return
      last = now
      el.textContent = frame(cols, rows, now / 1000)
    }

    const observer = new ResizeObserver(measure)
    observer.observe(el)
    measure()
    if (!still) raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      observer.disconnect()
    }
  }, [])

  return <pre ref={ref} className="ascii-waves" aria-hidden="true" />
}
