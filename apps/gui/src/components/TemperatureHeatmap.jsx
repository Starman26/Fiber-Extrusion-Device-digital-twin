// Temperature heatmap: time on x, °C on y. White band = raw spread per slice,
// dashed line = setpoint, bottom strip = heater duty.
import { useEffect, useMemo, useRef, useState } from 'react'

const STOPS = [
  [0, [29, 78, 137]],
  [0.22, [32, 138, 154]],
  [0.42, [92, 168, 86]],
  [0.62, [232, 196, 74]],
  [0.8, [226, 112, 62]],
  [1, [155, 34, 38]],
]
// Anything at or above 100 °C is drawn red.
const COLOR_RED_C = 100
const TIME_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]
const FONT = '11px "Segoe UI", system-ui, sans-serif'
const INK = '#6b6b70'
const AXIS = '#1a1a1a'

function thermal(u) {
  const x = Math.min(1, Math.max(0, u))
  let i = 1
  while (i < STOPS.length - 1 && STOPS[i][0] < x) i++
  const [u0, c0] = STOPS[i - 1]
  const [u1, c1] = STOPS[i]
  const t = (x - u0) / (u1 - u0 || 1)
  return c0.map((v, k) => Math.round(v + (c1[k] - v) * t))
}

function rgb(c) {
  return `rgb(${c[0]} ${c[1]} ${c[2]})`
}

function colorDomain(stats) {
  const max = Math.min(stats.cMax, COLOR_RED_C)
  const min = Math.min(stats.cMin, max - 1)
  return { min, max }
}

function mix(c0, c1, u) {
  return c0.map((v, k) => Math.round(v + (c1[k] - v) * u))
}

function lowerBound(arr, x) {
  let lo = 0
  let hi = arr.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (arr[mid] < x) lo = mid + 1
    else hi = mid
  }
  return lo
}

export function sessionStats(session) {
  let cMin = Infinity
  let cMax = -Infinity
  let nTemp = 0
  let dMax = 0
  let nDuty = 0
  for (let i = 0; i < session.t.length; i++) {
    for (const v of [session.filtered[i], session.raw[i]]) {
      if (!Number.isFinite(v)) continue
      nTemp++
      if (v < cMin) cMin = v
      if (v > cMax) cMax = v
    }
    if (Number.isFinite(session.duty[i])) {
      nDuty++
      if (session.duty[i] > dMax) dMax = session.duty[i]
    }
  }
  if (cMax - cMin < 1e-6) { cMin -= 1; cMax += 1 }
  return {
    t0: session.t[0],
    t1: session.t[session.t.length - 1],
    cMin,
    cMax,
    dMax: nDuty ? dMax : 0,
    hasDuty: nDuty > 0,
    nTemp,
  }
}

function yDomain(session, t0, t1) {
  let min = Infinity
  let max = -Infinity
  let n = 0
  const end = Math.min(session.t.length, lowerBound(session.t, t1) + 1)
  for (let i = lowerBound(session.t, t0); i < end; i++) {
    for (const v of [session.filtered[i], session.raw[i], session.setpoint[i]]) {
      if (!Number.isFinite(v)) continue
      n++
      if (v < min) min = v
      if (v > max) max = v
    }
  }
  if (!n) return { min: 0, max: 100 }
  if (max - min < 8) {
    const mid = (min + max) / 2
    min = mid - 4
    max = mid + 4
  }
  const pad = (max - min) * 0.08
  return { min: min - pad, max: max + pad }
}

function layout(w, h, hasDuty) {
  const left = 58
  const right = 72
  const top = 16
  const heaterH = hasDuty ? 14 : 0
  const heaterGap = hasDuty ? 8 : 0
  const bottom = 22 + heaterGap + heaterH
  return {
    plotX: left,
    plotY: top,
    plotW: Math.max(0, w - left - right),
    plotH: Math.max(0, h - top - bottom),
    heaterY: top + Math.max(0, h - top - bottom) + heaterGap,
    heaterH,
  }
}

function niceStep(span, count) {
  const raw = span / Math.max(1, count)
  const mag = 10 ** Math.floor(Math.log10(raw))
  const norm = raw / mag
  const step = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10
  return step * mag
}

function timeStep(span) {
  const target = span / 6
  return TIME_STEPS.find((step) => step >= target) ?? TIME_STEPS[TIME_STEPS.length - 1]
}

function formatClock(s) {
  const total = Math.max(0, Math.round(s))
  const m = Math.floor(total / 60)
  const sec = total % 60
  return `${m}:${String(sec).padStart(2, '0')}`
}

export function formatClockFine(s) {
  const m = Math.floor(Math.max(0, s) / 60)
  const sec = Math.max(0, s) - m * 60
  return `${m}:${sec.toFixed(1).padStart(4, '0')}`
}

function buildBins(session, t0, t1, cols) {
  const bins = Array.from({ length: cols }, () => ({
    n: 0, sum: 0, rawN: 0, rawMin: Infinity, rawMax: -Infinity, setN: 0, setSum: 0, dutyN: 0, dutySum: 0,
  }))
  const span = t1 - t0 || 1
  const end = lowerBound(session.t, t1 + 1e-4)
  for (let i = lowerBound(session.t, t0); i < end; i++) {
    const col = Math.min(cols - 1, Math.max(0, Math.floor(((session.t[i] - t0) / span) * cols)))
    const b = bins[col]
    const filtered = session.filtered[i]
    const raw = session.raw[i]
    const value = Number.isFinite(filtered) ? filtered : raw
    if (Number.isFinite(value)) { b.n++; b.sum += value }
    if (Number.isFinite(raw)) {
      b.rawN++
      if (raw < b.rawMin) b.rawMin = raw
      if (raw > b.rawMax) b.rawMax = raw
    }
    const set = session.setpoint[i]
    if (Number.isFinite(set)) { b.setN++; b.setSum += set }
    const duty = session.duty[i]
    if (Number.isFinite(duty)) { b.dutyN++; b.dutySum += duty }
  }
  return bins
}

// Short runs have fewer samples than pixel columns: carry each sample forward so the field stays solid.
function fillGaps(bins) {
  let prev = -1
  for (let i = 0; i < bins.length; i++) {
    if (!bins[i].n) continue
    if (prev >= 0) {
      for (let j = prev + 1; j < i; j++) bins[j] = bins[prev]
    }
    prev = i
  }
  return bins
}

function yOf(domain, geo, value) {
  return geo.plotY + ((domain.max - value) / (domain.max - domain.min)) * geo.plotH
}

function drawField(ctx, w, h, session, stats, view, domain, revealTime = null, colorOverride = null) {
  const geo = layout(w, h, stats.hasDuty)
  const dpr = window.devicePixelRatio || 1
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, w, h)
  if (geo.plotW < 8 || geo.plotH < 8) return geo

  const cols = Math.max(1, Math.floor(geo.plotW))
  const colW = geo.plotW / cols
  const bins = fillGaps(buildBins(session, view.t0, view.t1, cols))
  const color = colorOverride ?? colorDomain(stats)
  const spanC = color.max - color.min || 1
  const spanT = view.t1 - view.t0 || 1
  const shown = (i) => revealTime == null || view.t0 + ((i + 0.5) / cols) * spanT <= revealTime

  ctx.fillStyle = '#f4f6f8'
  ctx.fillRect(geo.plotX, geo.plotY, geo.plotW, geo.plotH)

  ctx.save()
  ctx.beginPath()
  ctx.rect(geo.plotX, geo.plotY, geo.plotW, geo.plotH)
  ctx.clip()
  for (let i = 0; i < cols; i++) {
    const b = bins[i]
    if (!b.n || !shown(i)) continue
    const x = geo.plotX + i * colW
    const mean = b.sum / b.n
    ctx.fillStyle = rgb(thermal((mean - color.min) / spanC))
    ctx.fillRect(x, geo.plotY, colW + 0.5, geo.plotH)
    if (b.rawN) {
      const yTop = yOf(domain, geo, b.rawMax)
      const yBot = yOf(domain, geo, b.rawMin)
      ctx.fillStyle = 'rgba(255,255,255,0.34)'
      ctx.fillRect(x, yTop, colW + 0.5, Math.max(1, yBot - yTop))
    }
  }
  ctx.restore()

  const yStep = niceStep(domain.max - domain.min, 5)
  const yDecimals = yStep >= 1 ? 0 : 1
  ctx.font = FONT
  ctx.textAlign = 'right'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = INK
  ctx.strokeStyle = 'rgba(26,26,26,0.14)'
  ctx.lineWidth = 1
  for (let v = Math.ceil(domain.min / yStep) * yStep; v <= domain.max + yStep * 1e-9; v += yStep) {
    const y = Math.round(yOf(domain, geo, v)) + 0.5
    if (y < geo.plotY || y > geo.plotY + geo.plotH) continue
    ctx.beginPath()
    ctx.moveTo(geo.plotX, y)
    ctx.lineTo(geo.plotX + geo.plotW, y)
    ctx.stroke()
    ctx.fillText(v.toFixed(yDecimals), geo.plotX - 8, y)
  }

  ctx.save()
  ctx.beginPath()
  ctx.rect(geo.plotX, geo.plotY, geo.plotW, geo.plotH)
  ctx.clip()
  for (let i = 0; i < cols; i++) {
    const b = bins[i]
    if (!b.n || !shown(i)) continue
    const x = geo.plotX + i * colW
    const y = yOf(domain, geo, b.sum / b.n)
    ctx.fillStyle = 'rgba(255,255,255,0.95)'
    ctx.fillRect(x, y - 1.4, colW + 0.5, 2.8)
    ctx.fillStyle = 'rgba(26,26,26,0.9)'
    ctx.fillRect(x, y - 0.45, colW + 0.5, 0.9)
  }
  ctx.restore()

  ctx.save()
  ctx.beginPath()
  ctx.rect(geo.plotX, geo.plotY, geo.plotW, geo.plotH)
  ctx.clip()
  ctx.setLineDash([4, 3])
  ctx.lineWidth = 3
  ctx.strokeStyle = 'rgba(255,255,255,0.9)'
  ctx.beginPath()
  let drawing = false
  for (let i = 0; i < cols; i++) {
    const b = bins[i]
    if (!b.setN || !shown(i)) { drawing = false; continue }
    const x = geo.plotX + (i + 0.5) * colW
    const y = yOf(domain, geo, b.setSum / b.setN)
    if (!drawing) { ctx.moveTo(x, y); drawing = true }
    else ctx.lineTo(x, y)
  }
  ctx.stroke()
  ctx.strokeStyle = AXIS
  ctx.lineWidth = 1
  ctx.stroke()
  ctx.restore()

  ctx.strokeStyle = '#e4e4e7'
  ctx.lineWidth = 1
  ctx.setLineDash([])
  ctx.strokeRect(geo.plotX + 0.5, geo.plotY + 0.5, geo.plotW - 1, geo.plotH - 1)

  const lx = geo.plotX + geo.plotW + 14
  const gradient = ctx.createLinearGradient(0, geo.plotY, 0, geo.plotY + geo.plotH)
  for (const [u, c] of STOPS) gradient.addColorStop(1 - u, rgb(c))
  ctx.fillStyle = gradient
  ctx.fillRect(lx, geo.plotY, 10, geo.plotH)
  ctx.strokeStyle = '#e4e4e7'
  ctx.strokeRect(lx + 0.5, geo.plotY + 0.5, 9, geo.plotH - 1)
  ctx.fillStyle = INK
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  ctx.fillText(String(Math.round(color.max)), lx + 14, geo.plotY + 2)
  ctx.fillText(String(Math.round((color.min + color.max) / 2)), lx + 14, geo.plotY + geo.plotH / 2)
  ctx.fillText(String(Math.round(color.min)), lx + 14, geo.plotY + geo.plotH - 2)
  ctx.textBaseline = 'bottom'
  ctx.fillText('°C', lx, geo.plotY - 3)

  const span = view.t1 - view.t0
  const step = timeStep(span)
  ctx.textBaseline = 'top'
  ctx.textAlign = 'center'
  const timeY = geo.heaterH ? geo.heaterY + geo.heaterH + 6 : geo.plotY + geo.plotH + 8
  for (let v = Math.ceil(view.t0 / step) * step; v <= view.t1 + step * 1e-9; v += step) {
    const x = geo.plotX + ((v - view.t0) / span) * geo.plotW
    if (x < geo.plotX + 12 || x > geo.plotX + geo.plotW - 12) continue
    ctx.fillText(formatClock(v), x, timeY)
  }

  if (stats.hasDuty && stats.dMax > 0) {
    const cold = [231, 231, 234]
    const hot = [60, 52, 137]
    for (let i = 0; i < cols; i++) {
      const b = bins[i]
      if (!b.dutyN || !shown(i)) continue
      const u = Math.min(1, (b.dutySum / b.dutyN) / stats.dMax)
      ctx.fillStyle = rgb(mix(cold, hot, u))
      ctx.fillRect(geo.plotX + i * colW, geo.heaterY, colW + 0.5, geo.heaterH)
    }
    ctx.strokeStyle = '#e4e4e7'
    ctx.strokeRect(geo.plotX + 0.5, geo.heaterY + 0.5, geo.plotW - 1, geo.heaterH - 1)
    ctx.fillStyle = INK
    ctx.textAlign = 'right'
    ctx.textBaseline = 'middle'
    ctx.fillText('heater', geo.plotX - 8, geo.heaterY + geo.heaterH / 2)
  }
  return geo
}

function drawCursor(ctx, w, h, geo, lines) {
  const dpr = window.devicePixelRatio || 1
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  if (!geo) return
  for (const line of lines) {
    if (line.x == null) continue
    const px = Math.round(line.x) + 0.5
    ctx.lineWidth = 3
    ctx.strokeStyle = 'rgba(255,255,255,0.92)'
    ctx.beginPath()
    ctx.moveTo(px, geo.plotY)
    ctx.lineTo(px, geo.plotY + geo.plotH)
    ctx.stroke()
    ctx.lineWidth = 1
    ctx.strokeStyle = line.color
    ctx.beginPath()
    ctx.moveTo(px, geo.plotY)
    ctx.lineTo(px, geo.plotY + geo.plotH)
    ctx.stroke()
  }
}

function nearestIndex(session, time) {
  let i = lowerBound(session.t, time)
  if (i >= session.t.length) i = session.t.length - 1
  if (i > 0 && Math.abs(session.t[i - 1] - time) < Math.abs(session.t[i] - time)) i--
  if (Number.isFinite(session.filtered[i]) || Number.isFinite(session.raw[i])) return i
  for (let d = 1; d < 40; d++) {
    if (i + d < session.t.length && (Number.isFinite(session.filtered[i + d]) || Number.isFinite(session.raw[i + d]))) return i + d
    if (i - d >= 0 && (Number.isFinite(session.filtered[i - d]) || Number.isFinite(session.raw[i - d]))) return i - d
  }
  return i
}

function fmtTemp(v) {
  return Number.isFinite(v) ? v.toFixed(1) : '–'
}

function fmtDuty(v) {
  return Number.isFinite(v) ? v.toFixed(0) : '–'
}

export default function TemperatureHeatmap({ session, range = null, onRangeChange = null, mark = null, reveal = false, onSeek = null, live = false, scale = null, dim = null }) {
  const stats = useMemo(() => sessionStats(session), [session])
  const [view, setView] = useState(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [hover, setHover] = useState(null)
  const [dragging, setDragging] = useState(false)
  const plotRef = useRef(null)
  const fieldRef = useRef(null)
  const cursorRef = useRef(null)
  const statsRef = useRef(stats)
  const dragRef = useRef(null)
  const rangeRef = useRef(range)
  const onRangeRef = useRef(onRangeChange)
  const onSeekRef = useRef(onSeek)
  const viewRef = useRef(view)
  statsRef.current = stats
  rangeRef.current = range
  onRangeRef.current = onRangeChange
  onSeekRef.current = onSeek
  viewRef.current = view

  const commit = (next) => {
    if (onRangeRef.current) onRangeRef.current(next)
    else setView(next)
  }
  const commitRef = useRef(commit)
  commitRef.current = commit

  const windowView = range ?? view ?? { t0: stats.t0, t1: stats.t1 }
  const domain = useMemo(() => yDomain(session, windowView.t0, windowView.t1), [session, windowView.t0, windowView.t1])
  const geo = size.w ? layout(size.w, size.h, stats.hasDuty) : null
  const revealTime = reveal && mark != null ? mark : null

  useEffect(() => {
    if (live) return
    setView(null)
    setHover(null)
  }, [session, live])

  useEffect(() => {
    const el = plotRef.current
    if (!el) return undefined
    const measure = () => setSize((current) => (
      current.w === el.clientWidth && current.h === el.clientHeight ? current : { w: el.clientWidth, h: el.clientHeight }
    ))
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const canvas = fieldRef.current
    if (!canvas || !size.w || !size.h) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = Math.round(size.w * dpr)
    canvas.height = Math.round(size.h * dpr)
    drawField(canvas.getContext('2d'), size.w, size.h, session, stats, windowView, domain, revealTime, scale)
  }, [session, stats, size.w, size.h, windowView.t0, windowView.t1, domain, revealTime, scale])

  useEffect(() => {
    const canvas = cursorRef.current
    if (!canvas || !size.w || !size.h) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = Math.round(size.w * dpr)
    canvas.height = Math.round(size.h * dpr)
    if (!geo) {
      drawCursor(canvas.getContext('2d'), size.w, size.h, null, [])
      return
    }
    const xOf = (time) => geo.plotX + ((time - windowView.t0) / (windowView.t1 - windowView.t0 || 1)) * geo.plotW
    const lines = []
    if (mark != null && mark >= windowView.t0 && mark <= windowView.t1) lines.push({ x: xOf(mark), color: '#1a1a1a' })
    if (hover?.inside) lines.push({ x: xOf(session.t[hover.index]), color: 'rgba(26,26,26,0.8)' })
    drawCursor(canvas.getContext('2d'), size.w, size.h, geo, lines)
  }, [hover, geo, session, size, windowView, mark])

  useEffect(() => {
    const el = plotRef.current
    if (!el) return undefined
    const onWheel = (e) => {
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      const x = e.clientX - rect.left
      const box = layout(el.clientWidth, el.clientHeight, statsRef.current.hasDuty)
      const ratio = Math.min(1, Math.max(0, (x - box.plotX) / (box.plotW || 1)))
      const factor = e.deltaY > 0 ? 1.18 : 1 / 1.18
      const full = statsRef.current
      const base = rangeRef.current ?? viewRef.current ?? { t0: full.t0, t1: full.t1 }
      const t0 = base.t0
      const t1 = base.t1
      const span0 = t1 - t0
      const time = t0 + ratio * span0
      const fullSpan = full.t1 - full.t0
      let span = span0 * factor
      if (span >= fullSpan) { commitRef.current(null); return }
      span = Math.max(2, span)
      let nt0 = time - ratio * span
      let nt1 = nt0 + span
      if (nt0 < full.t0) { nt1 += full.t0 - nt0; nt0 = full.t0 }
      if (nt1 > full.t1) { nt0 -= nt1 - full.t1; nt1 = full.t1 }
      nt0 = Math.max(full.t0, nt0)
      commitRef.current({ t0: nt0, t1: nt1 })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  const point = (e) => {
    const rect = plotRef.current.getBoundingClientRect()
    return { x: e.clientX - rect.left, y: e.clientY - rect.top }
  }

  const insidePlot = (p, box) => p.x >= box.plotX && p.x <= box.plotX + box.plotW && p.y >= box.plotY && p.y <= box.plotY + box.plotH

  const onPointerDown = (e) => {
    const box = layout(size.w, size.h, stats.hasDuty)
    const p = point(e)
    if (!insidePlot(p, box)) return
    dragRef.current = { x: p.x, t0: windowView.t0, t1: windowView.t1, moved: false }
    e.currentTarget.setPointerCapture(e.pointerId)
    setDragging(true)
  }

  const onPointerMove = (e) => {
    const box = layout(size.w, size.h, stats.hasDuty)
    const p = point(e)
    const drag = dragRef.current
    if (drag) {
      const dx = p.x - drag.x
      if (Math.abs(dx) > 3) drag.moved = true
      const span = drag.t1 - drag.t0
      const shift = (-dx / (box.plotW || 1)) * span
      let nt0 = drag.t0 + shift
      let nt1 = drag.t1 + shift
      if (nt0 < stats.t0) { nt1 += stats.t0 - nt0; nt0 = stats.t0 }
      if (nt1 > stats.t1) { nt0 -= nt1 - stats.t1; nt1 = stats.t1 }
      if (nt1 - nt0 >= stats.t1 - stats.t0 - 1e-6) commit(null)
      else commit({ t0: nt0, t1: nt1 })
    }
    if (!insidePlot(p, box)) {
      setHover((current) => (current?.inside ? { ...current, inside: false } : current))
      return
    }
    const time = windowView.t0 + ((p.x - box.plotX) / box.plotW) * (windowView.t1 - windowView.t0)
    const index = nearestIndex(session, time)
    setHover((current) => (current && current.inside && current.index === index ? current : { index, inside: true }))
  }

  const onPointerUp = (e) => {
    const drag = dragRef.current
    dragRef.current = null
    setDragging(false)
    if (!drag || drag.moved || !onSeekRef.current) return
    const box = layout(size.w, size.h, stats.hasDuty)
    const p = point(e)
    if (!insidePlot(p, box)) return
    const time = windowView.t0 + ((p.x - box.plotX) / (box.plotW || 1)) * (windowView.t1 - windowView.t0)
    onSeekRef.current(time)
  }

  const marked = mark == null ? null : nearestIndex(session, mark)
  const sampleIndex = hover?.inside ? hover.index : marked
  const sample = sampleIndex == null ? null : {
    t: session.t[sampleIndex],
    filtered: session.filtered[sampleIndex],
    raw: session.raw[sampleIndex],
    setpoint: session.setpoint[sampleIndex],
    duty: session.duty[sampleIndex],
  }

  let tip = null
  if (sample && hover?.inside && geo) {
    const span = windowView.t1 - windowView.t0
    const left = geo.plotX + ((sample.t - windowView.t0) / span) * geo.plotW
    const value = Number.isFinite(sample.filtered) ? sample.filtered : sample.raw
    const top = Number.isFinite(value) ? yOf(domain, geo, value) : geo.plotY + 16
    tip = { left, top, flip: left > geo.plotX + geo.plotW - 72, text: `${fmtTemp(value)} °C` }
  }

  return (
    <div className="heat">
      <div className="heat-key">
        <span><i className="heat-swatch heat-swatch-field" /> temperature</span>
        <span><i className="heat-swatch heat-swatch-raw" /> raw spread</span>
        <span><i className="heat-swatch heat-swatch-set" /> setpoint</span>
        {stats.hasDuty && <span><i className="heat-swatch heat-swatch-duty" /> heater</span>}
      </div>
      <div
        className={`heat-plot ${dragging ? 'dragging' : ''}`}
        ref={plotRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onDoubleClick={() => commit(null)}
      >
        <canvas ref={fieldRef} aria-label="Temperature over time" />
        {geo && dim?.filter(([a, b]) => b >= windowView.t0 && a <= windowView.t1).map(([a, b], i) => {
          const span = windowView.t1 - windowView.t0 || 1
          const xOf = (time) => geo.plotX + ((time - windowView.t0) / span) * geo.plotW
          const x0 = xOf(Math.max(a, windowView.t0))
          const x1 = xOf(Math.min(b, windowView.t1))
          const height = geo.plotH + (geo.heaterH ? geo.heaterH + 8 : 0)
          return <div key={i} className="heat-dim" style={{ left: x0, top: geo.plotY, width: Math.max(1, x1 - x0), height }} />
        })}
        <canvas ref={cursorRef} />
        {tip && (
          <div className="heat-tip" style={{ left: tip.left, top: tip.top, transform: tip.flip ? 'translate(calc(-100% - 10px), -50%)' : 'translate(10px, -50%)' }}>
            {tip.text}
          </div>
        )}
      </div>
      <div className="heat-readout">
        {sample ? (
          <>
            <span><span className="k">time</span><span className="v">{formatClockFine(sample.t)}</span></span>
            <span><span className="k">filtered °C</span><span className="v">{fmtTemp(sample.filtered)}</span></span>
            <span><span className="k">raw °C</span><span className="v">{fmtTemp(sample.raw)}</span></span>
            <span><span className="k">setpoint °C</span><span className="v">{fmtTemp(sample.setpoint)}</span></span>
            {stats.hasDuty && <span><span className="k">heater %</span><span className="v">{fmtDuty(sample.duty)}</span></span>}
          </>
        ) : (
          <span className="k">Scroll to zoom. Drag to move. Double-click to see the whole run.</span>
        )}
      </div>
    </div>
  )
}
