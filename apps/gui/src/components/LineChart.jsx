// series opts: axis: 'right', kind: 'points', dashed
// bands: [t0, t1] or { t0, t1, color, label }
// onRangeChange enables wheel zoom, drag pan, double-click reset.
import { useEffect, useId, useMemo, useRef, useState } from 'react'

const W = 640
const PAD = { left: 52, right: 14, top: 10, bottom: 30 }
const RIGHT_AXIS = 46
const MAX_POINTS = 2000

function niceStep(span, count) {
  const raw = span / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const norm = raw / mag
  const step = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10
  return step * mag
}

function ticks(min, max, count) {
  if (!(max > min)) return [{ v: min, label: String(min) }]
  const step = niceStep(max - min, count)
  const decimals = Math.max(0, -Math.floor(Math.log10(step)))
  const out = []
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push({ v: Number(v.toFixed(10)), label: v.toFixed(decimals) })
  return out
}

export const fmt = (v) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : Math.abs(v) >= 1 ? v.toFixed(2) : v.toFixed(3))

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

function extent(series, i0, i1, stride) {
  let yMin = Infinity
  let yMax = -Infinity
  for (const s of series) {
    const step = s.kind === 'points' ? 1 : stride
    for (let i = i0; i <= i1; i += step) {
      const v = s.values[i]
      if (Number.isFinite(v)) { if (v < yMin) yMin = v; if (v > yMax) yMax = v }
    }
  }
  if (!Number.isFinite(yMin)) return null
  if (yMax - yMin < 1e-9) { yMin -= 1; yMax += 1 }
  const padY = (yMax - yMin) * 0.06
  return [yMin - padY, yMax + padY]
}

export default function LineChart({ title, unit, unitRight = '', t, series, height = 230, xRange = null, cursorIndex = null, reveal = false, onSeek = null, onRangeChange = null, tools = null, bands = [], dim = null, dimFuture = true }) {
  const n = t?.length ?? 0
  const hasRight = series.some((s) => s.axis === 'right')
  const padRight = hasRight ? RIGHT_AXIS : PAD.right
  const padTop = unitRight ? PAD.top + 16 : PAD.top
  const i0 = xRange ? Math.max(0, lowerBound(t, xRange[0]) - 1) : 0
  const i1 = xRange ? Math.min(n - 1, lowerBound(t, xRange[1])) : n - 1
  const drawEnd = reveal && cursorIndex !== null && cursorIndex >= 0 ? Math.min(i1, cursorIndex) : i1
  const seriesKey = series.map((s) => s.name).join('|')
  const clipId = useId().replace(/:/g, '')
  const [tip, setTip] = useState(null)
  const plotRef = useRef(null)
  const dragRef = useRef(null)
  const zoomRef = useRef(null)
  zoomRef.current = {
    onRangeChange,
    onSeek,
    xRange,
    t0: t?.[0] ?? 0,
    t1: t?.[Math.max(0, n - 1)] ?? 0,
    padRight,
  }

  const view = useMemo(() => {
    if (!n || i1 < i0) return null
    const stride = Math.max(1, Math.ceil((Math.max(drawEnd, i0) - i0 + 1) / MAX_POINTS))
    const left = series.filter((s) => s.axis !== 'right')
    const right = series.filter((s) => s.axis === 'right')
    const yl = extent(left.length ? left : right, i0, i1, stride)
    if (!yl) return null
    const yr = right.length ? extent(right, i0, i1, stride) ?? yl : yl
    const xMin = xRange ? xRange[0] : t[i0]
    const xMax = xRange ? xRange[1] : t[i1]
    const plotW = W - PAD.left - padRight
    const plotH = height - padTop - PAD.bottom
    const sx = (x) => PAD.left + ((x - xMin) / (xMax - xMin || 1)) * plotW
    const syOf = ([lo, hi]) => (y) => padTop + (1 - (y - lo) / (hi - lo)) * plotH
    const sy = syOf(yl)
    const syR = syOf(yr)
    const scale = (s) => (s.axis === 'right' ? syR : sy)
    const paths = series.map((s) => {
      const f = scale(s)
      if (drawEnd < i0) return s.kind === 'points' ? [] : ''
      if (s.kind === 'points') {
        const pts = []
        for (let i = i0; i <= drawEnd; i += 1) {
          const v = s.values[i]
          if (Number.isFinite(v)) pts.push([sx(t[i]), f(v)])
        }
        const step = Math.max(1, Math.ceil(pts.length / (2 * MAX_POINTS)))
        return pts.filter((_, k) => k % step === 0)
      }
      let d = ''
      let pen = false
      const last = (drawEnd - i0) % stride !== 0 ? drawEnd : -1
      for (let i = i0; i <= drawEnd; i += stride) {
        const v = s.values[i]
        if (!Number.isFinite(v)) { pen = false; continue }
        d += `${pen ? 'L' : 'M'}${sx(t[i]).toFixed(1)} ${f(v).toFixed(1)}`
        pen = true
      }
      if (last > i0) {
        const v = s.values[last]
        if (Number.isFinite(v)) d += `${pen ? 'L' : 'M'}${sx(t[last]).toFixed(1)} ${f(v).toFixed(1)}`
      }
      return d
    })
    return { xMin, xMax, yMin: yl[0], yMax: yl[1], yr, sx, sy, syR, scale, plotW, plotH, paths }
  }, [t, seriesKey, i0, i1, drawEnd, height, padRight, padTop, xRange?.[0], xRange?.[1]])  // eslint-disable-line react-hooks/exhaustive-deps

  const ready = !!view
  useEffect(() => {
    if (!ready) return undefined
    const el = plotRef.current
    if (!el) return undefined
    const onWheel = (e) => {
      const z = zoomRef.current
      if (!z?.onRangeChange) return
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      const px = ((e.clientX - rect.left) / (rect.width || 1)) * W
      const plotW = W - PAD.left - z.padRight
      const ratio = Math.min(1, Math.max(0, (px - PAD.left) / (plotW || 1)))
      const view0 = z.xRange ? z.xRange[0] : z.t0
      const view1 = z.xRange ? z.xRange[1] : z.t1
      const factor = e.deltaY > 0 ? 1.18 : 1 / 1.18
      const span0 = view1 - view0 || 1
      const time = view0 + ratio * span0
      let span = span0 * factor
      if (span >= z.t1 - z.t0) { z.onRangeChange(null); return }
      span = Math.max(2, span)
      let nt0 = time - ratio * span
      let nt1 = nt0 + span
      if (nt0 < z.t0) { nt1 += z.t0 - nt0; nt0 = z.t0 }
      if (nt1 > z.t1) { nt0 -= nt1 - z.t1; nt1 = z.t1 }
      z.onRangeChange({ t0: Math.max(z.t0, nt0), t1: Math.min(z.t1, nt1) })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [ready])

  if (!view) return null
  const { xMin, xMax, yMin, yMax, yr, sx, sy, syR, scale, plotW, plotH, paths } = view
  const cursorT = cursorIndex !== null && cursorIndex >= 0 && cursorIndex < n ? t[cursorIndex] : null
  const cursorVisible = cursorT !== null && cursorT >= xMin && cursorT <= xMax
  const cursorX = cursorVisible ? sx(cursorT) : PAD.left
  const plotRight = PAD.left + plotW
  const dimRight = dimFuture && !reveal && cursorVisible && cursorX < plotRight
  const unitOf = (s) => (s.axis === 'right' ? unitRight : unit) || ''
  const onMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const px = ((e.clientX - rect.left) / rect.width) * W
    const py = ((e.clientY - rect.top) / rect.height) * height
    const xVal = xMin + ((px - PAD.left) / (plotW || 1)) * (xMax - xMin)
    let i = lowerBound(t, xVal)
    let best = null
    let bestD = 12 * 12
    for (const s of series) {
      for (let k = Math.max(i0, i - 4); k <= Math.min(drawEnd, i + 4); k += 1) {
        const v = s.values[k]
        if (!Number.isFinite(v)) continue
        const cx = sx(t[k])
        const cy = scale(s)(v)
        const d = (cx - px) ** 2 + (cy - py) ** 2
        if (d < bestD) {
          bestD = d
          best = { name: s.name, v, unit: unitOf(s), left: (cx / W) * 100, top: (cy / height) * 100 }
        }
      }
    }
    setTip((prev) => {
      if (!best) return prev ? null : prev
      if (prev && prev.name === best.name && prev.v === best.v) return prev
      return best
    })
  }
  const hitAt = (e) => {
    const z = zoomRef.current
    const rect = e.currentTarget.getBoundingClientRect()
    const px = ((e.clientX - rect.left) / (rect.width || 1)) * W
    const plotW = W - PAD.left - z.padRight
    const view0 = z.xRange ? z.xRange[0] : z.t0
    const view1 = z.xRange ? z.xRange[1] : z.t1
    const ratio = Math.min(1, Math.max(0, (px - PAD.left) / (plotW || 1)))
    return { plotW, inside: px >= PAD.left && px <= PAD.left + plotW, time: view0 + ratio * (view1 - view0) }
  }
  const onPointerDown = (e) => {
    const z = zoomRef.current
    if (!z?.onRangeChange) return
    const hit = hitAt(e)
    if (!hit.inside) return
    const view0 = z.xRange ? z.xRange[0] : z.t0
    const view1 = z.xRange ? z.xRange[1] : z.t1
    dragRef.current = { x: e.clientX, t0: view0, t1: view1, moved: false }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const onPointerMoveDrag = (e) => {
    const drag = dragRef.current
    const z = zoomRef.current
    if (!drag || !z?.onRangeChange) return
    const rect = e.currentTarget.getBoundingClientRect()
    const dx = ((e.clientX - drag.x) / (rect.width || 1)) * W
    if (Math.abs(e.clientX - drag.x) > 3) drag.moved = true
    const plotW = W - PAD.left - z.padRight
    const span = drag.t1 - drag.t0
    const shift = (-dx / (plotW || 1)) * span
    let nt0 = drag.t0 + shift
    let nt1 = drag.t1 + shift
    if (nt0 < z.t0) { nt1 += z.t0 - nt0; nt0 = z.t0 }
    if (nt1 > z.t1) { nt0 -= nt1 - z.t1; nt1 = z.t1 }
    if (nt1 - nt0 >= z.t1 - z.t0 - 1e-6) z.onRangeChange(null)
    else z.onRangeChange({ t0: nt0, t1: nt1 })
  }
  const onPointerUp = (e) => {
    const drag = dragRef.current
    dragRef.current = null
    if (drag?.moved) return
    const z = zoomRef.current
    if (!z?.onSeek) return
    const hit = hitAt(e)
    if (hit.inside) z.onSeek(hit.time)
  }
  const onDoubleClick = () => { zoomRef.current?.onRangeChange?.(null) }
  const traces = (keySuffix, opacity) => series.map((s, k) => (s.kind === 'points'
    ? <g key={`${s.name}${keySuffix}`} fill={s.color} opacity={opacity}>{paths[k].map(([x, y], i) => <circle key={i} cx={x.toFixed(1)} cy={y.toFixed(1)} r={1.8} />)}</g>
    : <path key={`${s.name}${keySuffix}`} d={paths[k]} fill="none" stroke={s.color} strokeWidth={s.dashed ? 1.4 : s.axis === 'right' ? 1.1 : 1.6} strokeDasharray={s.dashed ? '6 4' : undefined} opacity={opacity} />
  ))

  return (
    <figure className="chart" data-chart={title}>
      <figcaption className="chart-head">
        <span className="chart-title">{title}{unit ? <span className="chart-unit"> ({unit})</span> : null}{tools}</span>
        <span className="chart-legend">
          {series.map((s) => {
            let v = cursorIndex !== null ? s.values[cursorIndex] : [...s.values].reverse().find(Number.isFinite)
            if (s.kind === 'points' && cursorIndex !== null) { for (let i = cursorIndex; i >= 0 && !Number.isFinite(v); i -= 1) v = s.values[i] }
            return (
              <span key={s.name} className="legend-item">
                <span className={`swatch ${s.dashed ? 'dashed' : ''}`} style={{ '--c': s.color }} />
                {s.name}: {Number.isFinite(v) ? fmt(v) : '-'}
              </span>
            )
          })}
        </span>
      </figcaption>
      <div
        className={`chart-plot${onRangeChange ? ' zoomable' : ''}`}
        ref={plotRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMoveDrag}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onDoubleClick={onDoubleClick}
      >
      <svg viewBox={`0 0 ${W} ${height}`} className="chart-svg" role="img" aria-label={title} onMouseMove={onMove} onMouseLeave={() => setTip(null)}>
        {ticks(yMin, yMax, 5).map(({ v, label }) => (
          <g key={`y${v}`}>
            <line x1={PAD.left} x2={W - PAD.right} y1={sy(v)} y2={sy(v)} className="grid" />
            <text x={PAD.left - 6} y={sy(v)} className="tick y">{label}</text>
          </g>
        ))}
        {hasRight && ticks(yr[0], yr[1], 5).map(({ v, label }) => (
          <text key={`r${v}`} x={W - padRight + 6} y={syR(v)} className="tick r">{label}</text>
        ))}
        {hasRight && unitRight && <text x={W - 4} y={12} className="axis-label r">{unitRight}</text>}
        {ticks(xMin, xMax, 6).map(({ v, label }) => (
          <g key={`x${v}`}>
            <line x1={sx(v)} x2={sx(v)} y1={padTop} y2={height - PAD.bottom} className="grid" />
            <text x={sx(v)} y={height - PAD.bottom + 14} className="tick x">{label}</text>
          </g>
        ))}
        <text x={W - padRight} y={height - 4} className="axis-label">Time (s)</text>
        <rect x={PAD.left} y={padTop} width={plotW} height={plotH} className="frame" />
        {bands.map((band) => (Array.isArray(band) ? { t0: band[0], t1: band[1] } : band))
          .filter(({ t0: a, t1: b }) => b >= xMin && a <= xMax)
          .map(({ t0: a, t1: b, color, label }, i) => {
            const x0 = sx(Math.max(a, xMin))
            const w = Math.max(1, sx(Math.min(b, xMax)) - x0)
            return (
              <g key={`band${i}`}>
                <rect className={color ? 'band-color' : 'band'} x={x0} y={padTop} width={w} height={plotH} style={color ? { fill: color } : undefined} />
                {label && w > label.length * 5.2 && <text x={x0 + w / 2} y={padTop + 11} className="band-label">{label}</text>}
              </g>
            )
          })}
        {dimRight && (
          <defs>
            <clipPath id={`${clipId}-past`}><rect x={PAD.left} y={padTop} width={Math.max(0, cursorX - PAD.left)} height={plotH} /></clipPath>
            <clipPath id={`${clipId}-future`}><rect x={cursorX} y={padTop} width={Math.max(0, plotRight - cursorX)} height={plotH} /></clipPath>
          </defs>
        )}
        {dimRight ? (
          <>
            <g clipPath={`url(#${clipId}-future)`}>{traces('-dim', 0.35)}</g>
            <g clipPath={`url(#${clipId}-past)`}>{traces('', 1)}</g>
          </>
        ) : traces('', 1)}
        {dim?.filter(([a, b]) => b >= xMin && a <= xMax).map(([a, b], i) => (
          <rect key={`dim${i}`} className="chart-dim" x={sx(Math.max(a, xMin))} y={padTop} width={Math.max(1.2, sx(Math.min(b, xMax)) - sx(Math.max(a, xMin)))} height={plotH} />
        ))}
        {dim?.length > 0 && <rect x={PAD.left} y={padTop} width={plotW} height={plotH} className="frame" />}
        {cursorVisible && (
          <g className="cursor">
            <line x1={sx(cursorT)} x2={sx(cursorT)} y1={padTop} y2={height - PAD.bottom} />
            {series.map((s) => (Number.isFinite(s.values[cursorIndex])
              ? <circle key={s.name} cx={sx(cursorT)} cy={scale(s)(s.values[cursorIndex])} r={3.5} fill={s.color} />
              : null))}
          </g>
        )}
      </svg>
      {tip && (
        <div className="chart-tip" style={{ left: `${tip.left}%`, top: `${tip.top}%` }}>
          {tip.name}: {fmt(tip.v)}{tip.unit ? ` ${tip.unit}` : ''}
        </div>
      )}
      </div>
    </figure>
  )
}
