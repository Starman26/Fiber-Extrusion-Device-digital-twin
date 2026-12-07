import { useEffect, useRef } from 'react'

// A click on the empty background sends out a ring of ASCII characters from that point.
const RAMP = '.·:-=+*#'
const CELL_W = 9
const CELL_H = 14
const LIFE_MS = 1300
const SPEED = 0.42 // ring radius, px per ms
const BAND = 46 // ring thickness in px
// Clicks on these belong to the control, not to the background
const CONTROLS = 'button, input, textarea, select, a, label, .playback-library-row'

export default function AsciiRipple() {
  const ref = useRef(null)

  useEffect(() => {
    const canvas = ref.current
    const area = canvas?.parentElement
    if (!area) return undefined
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined
    const draw = canvas.getContext('2d')
    let ripples = []
    let raf = 0

    const tick = (now) => {
      const width = canvas.clientWidth
      const height = canvas.clientHeight
      const scale = window.devicePixelRatio || 1
      if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
        canvas.width = Math.round(width * scale)
        canvas.height = Math.round(height * scale)
      }
      draw.setTransform(scale, 0, 0, scale, 0, 0)
      draw.clearRect(0, 0, width, height)
      draw.font = '12px Consolas, monospace'
      draw.textBaseline = 'top'
      ripples = ripples.filter((r) => now - r.start < LIFE_MS)
      for (const r of ripples) {
        const age = Math.max(0, now - r.start)
        const radius = age * SPEED
        const fade = 1 - age / LIFE_MS
        const reach = radius + BAND
        // only the cells in the square around the ring
        for (let row = Math.floor((r.y - reach) / CELL_H); row <= (r.y + reach) / CELL_H; row += 1) {
          for (let col = Math.floor((r.x - reach) / CELL_W); col <= (r.x + reach) / CELL_W; col += 1) {
            const x = col * CELL_W
            const y = row * CELL_H
            const off = Math.abs(Math.hypot(x - r.x, y - r.y) - radius)
            if (off > BAND) continue
            const wobble = 0.8 + 0.2 * Math.sin(col * 1.7 + row * 2.3 + age * 0.02)
            const level = (1 - off / BAND) * wobble
            draw.fillStyle = `rgba(26, 26, 26, ${(0.3 * level * fade).toFixed(3)})`
            draw.fillText(RAMP[Math.min(RAMP.length - 1, Math.floor(level * RAMP.length))], x, y)
          }
        }
      }
      raf = ripples.length ? requestAnimationFrame(tick) : 0
      if (!raf) draw.clearRect(0, 0, width, height)
    }

    const onDown = (event) => {
      if (event.button !== 0 || event.target.closest(CONTROLS)) return
      const box = canvas.getBoundingClientRect()
      ripples = [...ripples.slice(-5), { x: event.clientX - box.left, y: event.clientY - box.top, start: performance.now() }]
      if (!raf) raf = requestAnimationFrame(tick)
    }

    area.addEventListener('pointerdown', onDown)
    return () => {
      area.removeEventListener('pointerdown', onDown)
      cancelAnimationFrame(raf)
    }
  }, [])

  return <canvas ref={ref} className="ascii-ripple" aria-hidden="true" />
}
