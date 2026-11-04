import { useEffect, useMemo, useState } from 'react'

const PREFERRED = ['spooler', 'heater']

export function correlationOptions(session) {
  const extruder = session.extruder?.some(Number.isFinite) ? session.extruder : session.extrusion
  const fan = session.fan?.some(Number.isFinite) ? session.fan : session.fanCmd
  return [
    ['temperature', 'Temperature', '°C', session.filtered],
    ['heater', 'Heater', '%', session.duty],
    ['spooler', 'Spooler', 'rpm', session.spooler],
    ['spoolerDuty', 'Spooler duty', '%', session.spoolerDuty],
    ['extruder', 'Extruder', 'rpm', extruder],
    ['fan', 'Fan', '%', fan],
  ].filter((item) => item[3]?.some(Number.isFinite))
    .map(([id, label, unit, values]) => ({ id, label, unit, values }))
}

export function hasCorrelation(session) {
  return !!session.diameter?.some(Number.isFinite) && correlationOptions(session).length > 0
}

function defaultIds(options) {
  const present = new Set(options.map((option) => option.id))
  const preferred = PREFERRED.filter((id) => present.has(id))
  const chosen = preferred.length ? preferred : options.slice(0, 2).map((option) => option.id)
  return new Set(chosen)
}

function relate(xs, ys, i0, i1) {
  let n = 0
  let sx = 0
  let sy = 0
  let sxx = 0
  let syy = 0
  let sxy = 0
  let xmin = Infinity
  let xmax = -Infinity
  let ymin = Infinity
  let ymax = -Infinity
  const end = Math.min(i1, xs.length - 1, ys.length - 1)
  for (let i = Math.max(0, i0); i <= end; i++) {
    const x = xs[i]
    const y = ys[i]
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue
    n += 1
    sx += x
    sy += y
    sxx += x * x
    syy += y * y
    sxy += x * y
    if (x < xmin) xmin = x
    if (x > xmax) xmax = x
    if (y < ymin) ymin = y
    if (y > ymax) ymax = y
  }
  const empty = { r: null, n, xmin, xmax, ymin, ymax, slope: 0, intercept: 0 }
  if (n < 3) return empty
  const mx = sx / n
  const my = sy / n
  const vx = sxx / n - mx * mx
  const vy = syy / n - my * my
  if (vx <= 1e-12 || vy <= 1e-12) return { ...empty, intercept: my }
  const cov = sxy / n - mx * my
  const r = Math.max(-1, Math.min(1, cov / Math.sqrt(vx * vy)))
  const slope = cov / vx
  return { r, n, xmin, xmax, ymin, ymax, slope, intercept: my - slope * mx }
}

function describe(stat) {
  if (stat.n < 3) return 'not enough samples'
  if (stat.r == null) return 'no variation'
  const mag = Math.abs(stat.r)
  if (mag < 0.05) return 'Little'
  const level = mag >= 0.7 ? 'Strong' : mag >= 0.4 ? 'Moderate' : 'Weak'
  return `${level} ${stat.r > 0 ? 'positive' : 'negative'}`
}

function formatR(r) {
  if (r == null) return '—'
  return `${r > 0 ? '+' : ''}${r.toFixed(2)}`
}

function formatTick(value) {
  const abs = Math.abs(value)
  if (abs >= 100) return value.toFixed(0)
  if (abs >= 10) return value.toFixed(1)
  return value.toFixed(2)
}

function CorrelationBar({ label, detail, stat }) {
  const r = stat.r
  const mag = r == null ? 0 : Math.abs(r) * 50
  return (
    <li className="correlation-row">
      <span className="correlation-name">{label}</span>
      <span className="correlation-track" aria-hidden="true">
        <span className="correlation-zero" />
        {r != null && (
          <span
            className={`correlation-fill${r < 0 ? ' neg' : ''}`}
            style={r < 0 ? { right: '50%', width: `${mag}%` } : { left: '50%', width: `${mag}%` }}
          />
        )}
      </span>
      <strong className="correlation-r">{formatR(r)}</strong>
      <span className="correlation-detail">{detail} · {describe(stat)}</span>
    </li>
  )
}

function Scatter({ stat, xs, ys, i0, i1, xLabel, yLabel }) {
  const width = 360
  const height = 220
  const pad = { left: 46, right: 14, top: 22, bottom: 36 }
  const plotW = width - pad.left - pad.right
  const plotH = height - pad.top - pad.bottom
  const span = Math.max(1, i1 - i0)
  const step = Math.max(1, Math.ceil(span / 700))
  const points = []
  for (let i = Math.max(0, i0); i <= i1 && i < xs.length; i += step) {
    const x = xs[i]
    const y = ys[i]
    if (Number.isFinite(x) && Number.isFinite(y)) points.push([x, y])
  }
  const xSpan = stat.xmax - stat.xmin || 1
  const ySpan = stat.ymax - stat.ymin || 1
  const sx = (value) => pad.left + ((value - stat.xmin) / xSpan) * plotW
  const sy = (value) => pad.top + (1 - (value - stat.ymin) / ySpan) * plotH
  const y0 = stat.intercept + stat.slope * stat.xmin
  const y1 = stat.intercept + stat.slope * stat.xmax
  const clipId = `corr-${xLabel.replace(/[^a-z0-9]+/gi, '')}`
  return (
    <figure className="correlation-plot">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${xLabel} against ${yLabel}, ${formatR(stat.r)}`}>
        <text className="correlation-axis" x={pad.left} y={14}>{yLabel}</text>
        <line x1={pad.left} x2={pad.left} y1={pad.top} y2={height - pad.bottom} />
        <line x1={pad.left} x2={width - pad.right} y1={height - pad.bottom} y2={height - pad.bottom} />
        <text x={pad.left - 8} y={pad.top + 4} textAnchor="end">{formatTick(stat.ymax)}</text>
        <text x={pad.left - 8} y={height - pad.bottom} textAnchor="end">{formatTick(stat.ymin)}</text>
        <text x={pad.left} y={height - pad.bottom + 16}>{formatTick(stat.xmin)}</text>
        <text x={width - pad.right} y={height - pad.bottom + 16} textAnchor="end">{formatTick(stat.xmax)}</text>
        <text className="correlation-axis" x={pad.left + plotW / 2} y={height - 6} textAnchor="middle">{xLabel}</text>
        <clipPath id={clipId}><rect x={pad.left} y={pad.top} width={plotW} height={plotH} /></clipPath>
        <g clipPath={`url(#${clipId})`}>
          {points.map(([x, y], index) => <circle key={index} cx={sx(x)} cy={sy(y)} r="1.6" />)}
          {stat.r != null && <line className="correlation-fit" x1={sx(stat.xmin)} y1={sy(y0)} x2={sx(stat.xmax)} y2={sy(y1)} />}
        </g>
        <text className="correlation-badge" x={width - pad.right} y={14} textAnchor="end">{formatR(stat.r)}</text>
      </svg>
    </figure>
  )
}

export default function CorrelationAnalysis({ session, i0, i1, trimmed }) {
  const options = useMemo(() => correlationOptions(session), [session])
  const [picked, setPicked] = useState(() => defaultIds(options))

  useEffect(() => {
    setPicked(defaultIds(correlationOptions(session)))
  }, [session])

  const stats = useMemo(() => {
    const chosen = options.filter((option) => picked.has(option.id))
    const withDiameter = chosen.map((option) => ({
      ...option,
      ...relate(option.values, session.diameter, i0, i1),
    }))
    const between = []
    for (let i = 0; i < chosen.length; i++) {
      for (let j = i + 1; j < chosen.length; j++) {
        between.push({
          id: `${chosen[i].id}:${chosen[j].id}`,
          label: `${chosen[i].label} and ${chosen[j].label}`,
          ...relate(chosen[i].values, chosen[j].values, i0, i1),
        })
      }
    }
    return { withDiameter, between }
  }, [options, picked, session, i0, i1])

  const samples = stats.withDiameter[0]?.n ?? 0

  const toggle = (id) => {
    setPicked((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <div className="correlation">
      <div className="playback-meta">
        <span>{trimmed ? 'Selected range' : 'Whole session'}</span>
        {samples > 0 && <span>{samples.toLocaleString()} samples</span>}
        <span>against diameter</span>
      </div>
      <div className="correlation-picks" role="group" aria-label="Variables to compare">
        {options.map((option) => (
          <button
            key={option.id}
            type="button"
            className="playback-pill correlation-pick"
            aria-pressed={picked.has(option.id)}
            onClick={() => toggle(option.id)}
          >
            {option.label}
          </button>
        ))}
      </div>
      {stats.withDiameter.length === 0 ? (
        <p className="correlation-empty">Choose variables to compare with diameter.</p>
      ) : (
        <>
          <div className="correlation-plots">
            {stats.withDiameter.map((item) => (
              <Scatter
                key={item.id}
                stat={item}
                xs={item.values}
                ys={session.diameter}
                i0={i0}
                i1={i1}
                xLabel={`${item.label} (${item.unit})`}
                yLabel="Diameter (mm)"
              />
            ))}
          </div>
          <ul className="correlation-list">
            {stats.withDiameter.map((item) => (
              <CorrelationBar key={item.id} label={item.label} detail="with diameter" stat={item} />
            ))}
            {stats.between.map((item) => (
              <CorrelationBar key={item.id} label={item.label} detail="between them" stat={item} />
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
