import { useEffect, useRef, useState } from 'react'
import { TARGET_TOL_MM, countFlags, countRuns, flaggedNear } from '../diameterFilters.js'

const DIAMETER_FULL_MM = 1.5
const DIAMETER_STEP_S = 1.6
const DIAMETER_ROW_PX = 5

function nearestIndex(times, time) {
  let lo = 0
  let hi = times.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (times[mid] < time) lo = mid + 1
    else hi = mid
  }
  if (lo >= times.length) return times.length - 1
  if (lo > 0 && Math.abs(times[lo - 1] - time) < Math.abs(times[lo] - time)) return lo - 1
  return lo
}

export function hasDiameter(session) {
  return Boolean(session?.diameter?.some(Number.isFinite) || session?.diameterIg?.some(Number.isFinite))
}

const FILTERS = [
  { id: 'target', label: 'On target' },
  { id: 'anomaly', label: 'Anomaly' },
  { id: 'steps', label: 'Steps' },
]

function filterDetail(id, marks) {
  if (id === 'target' && !marks?.hasSetpoint) return 'No diameter setpoint in this session'
  if (id === 'target') return `${countFlags(marks.target)} samples within ${TARGET_TOL_MM.toFixed(2)} mm`
  if (id === 'anomaly') {
    const n = countFlags(marks?.anomaly)
    return n === 1 ? '1 diameter spike' : `${n} diameter spikes`
  }
  const n = countRuns(marks?.steps)
  return n === 1 ? '1 drop from above 0.1 mm to 0' : `${n} drops from above 0.1 mm to 0`
}

function liveLayers(traces) {
  return (traces || []).filter((trace) => trace.values?.some((v) => Number.isFinite(v) && v > (trace.min ?? 0)))
}

function sampleLength(sample, min = 0) {
  const knownSample = Number.isFinite(sample) && sample > min
  const u = knownSample ? Math.min(1, sample / DIAMETER_FULL_MM) : 0
  return { knownSample, length: knownSample ? Math.round(8 + u * 80) : 0 }
}

function preferredValue(layers, index) {
  for (const trace of layers) {
    const sample = trace.values?.[index]
    if (Number.isFinite(sample) && sample > (trace.min ?? 0)) return sample
  }
  return NaN
}

export default function DiameterGauge({ session, cursor, onSeek, source: sourceProp = null, onSource = null, filter = null, onFilter = null, marks = null, traces = null }) {
  const gaugeRef = useRef(null)
  const boxRef = useRef(null)
  const [count, setCount] = useState(24)
  const [offset, setOffset] = useState(0)
  const [scrubbing, setScrubbing] = useState(false)
  const [sourceState, setSourceState] = useState(() => (session.diameter?.some(Number.isFinite) ? 'camera' : 'sensor'))
  const [filterOpen, setFilterOpen] = useState(false)
  const filterRef = useRef(null)
  const source = sourceProp ?? sourceState
  const setSource = (next) => {
    onSource?.(next)
    if (sourceProp == null) setSourceState(next)
  }
  const cursorRef = useRef(cursor)
  const seekRef = useRef(onSeek)
  const sessionRef = useRef(session)
  const offsetRef = useRef(0)
  const headRef = useRef(session.t[cursor] ?? session.t[0])
  const expectRef = useRef(null)
  const scrubbingRef = useRef(false)
  const dragRef = useRef(null)
  cursorRef.current = cursor
  seekRef.current = onSeek
  sessionRef.current = session

  useEffect(() => {
    const next = session.diameter?.some(Number.isFinite) ? 'camera' : 'sensor'
    if (sourceProp == null) setSourceState(next)
    else onSource?.(next)
  }, [session]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!filterOpen) return undefined
    const onPointer = (event) => {
      if (!filterRef.current?.contains(event.target)) setFilterOpen(false)
    }
    const onKey = (event) => { if (event.key === 'Escape') setFilterOpen(false) }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [filterOpen])

  useEffect(() => {
    const el = boxRef.current
    if (!el) return undefined
    const measure = () => {
      const next = Math.max(16, Math.floor(el.clientHeight / DIAMETER_ROW_PX))
      setCount((current) => (current === next ? current : next))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const head = session.t[cursor] ?? session.t[0]
    if (scrubbingRef.current) return
    if (expectRef.current !== null && Math.abs(headRef.current - head) < 0.2) {
      expectRef.current = null
      return
    }
    expectRef.current = null
    headRef.current = head
    if (offsetRef.current !== 0) {
      offsetRef.current = 0
      setOffset(0)
    }
  }, [cursor, session])

  const moveBy = (dy) => {
    const shift = offsetRef.current + dy
    const rows = Math.trunc(shift / DIAMETER_ROW_PX)
    offsetRef.current = shift - rows * DIAMETER_ROW_PX
    setOffset(offsetRef.current)
    if (rows === 0) return
    const next = headRef.current + rows * DIAMETER_STEP_S
    headRef.current = next
    expectRef.current = next
    seekRef.current?.(next)
  }
  const moveRef = useRef(moveBy)
  moveRef.current = moveBy

  useEffect(() => {
    const el = gaugeRef.current
    if (!el) return undefined
    const onWheel = (event) => {
      event.preventDefault()
      const line = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? el.clientHeight : 1
      moveRef.current(event.deltaY * line)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  const onPointerDown = (event) => {
    if (event.button !== 0) return
    dragRef.current = {
      y: event.clientY,
      shift0: offsetRef.current,
      time: headRef.current,
      moved: false,
      applied: headRef.current,
    }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  const onPointerMove = (event) => {
    const drag = dragRef.current
    if (!drag || !event.currentTarget.hasPointerCapture(event.pointerId)) return
    const dy = drag.y - event.clientY
    if (Math.abs(dy) > 3) {
      drag.moved = true
      if (!scrubbingRef.current) {
        scrubbingRef.current = true
        setScrubbing(true)
      }
    }
    if (!drag.moved) return
    const shift = drag.shift0 + dy
    const rows = Math.trunc(shift / DIAMETER_ROW_PX)
    offsetRef.current = shift - rows * DIAMETER_ROW_PX
    setOffset(offsetRef.current)
    const next = drag.time + rows * DIAMETER_STEP_S
    if (drag.applied === next) return
    drag.applied = next
    headRef.current = next
    expectRef.current = next
    seekRef.current?.(next)
  }

  const finishDrag = (event) => {
    const drag = dragRef.current
    const moved = !!drag?.moved
    dragRef.current = null
    scrubbingRef.current = false
    setScrubbing(false)
    if (moved) {
      offsetRef.current = 0
      setOffset(0)
      expectRef.current = null
      const times = sessionRef.current.t
      const shown = times[cursorRef.current]
      if (Number.isFinite(shown)) headRef.current = shown
      return
    }
    if (!event || event.type === 'pointercancel') return
    const hit = document.elementFromPoint(event.clientX, event.clientY)
    const time = Number(hit?.closest?.('.diameter-gauge-row')?.dataset?.time)
    if (Number.isFinite(time)) jump(time)
  }

  const jump = (time) => {
    offsetRef.current = 0
    setOffset(0)
    headRef.current = time
    expectRef.current = time
    seekRef.current?.(time)
  }

  const onKeyDown = (event) => {
    const times = session.t
    const span = times[times.length - 1] - times[0]
    if (event.key === 'ArrowDown') { event.preventDefault(); jump(headRef.current + DIAMETER_STEP_S) }
    else if (event.key === 'ArrowUp') { event.preventDefault(); jump(headRef.current - DIAMETER_STEP_S) }
    else if (event.key === 'PageDown') { event.preventDefault(); jump(headRef.current + span * 0.1) }
    else if (event.key === 'PageUp') { event.preventDefault(); jump(headRef.current - span * 0.1) }
    else if (event.key === 'Home') { event.preventDefault(); jump(times[0]) }
    else if (event.key === 'End') { event.preventDefault(); jump(times[times.length - 1]) }
  }

  const hasCamera = session.diameter?.some(Number.isFinite)
  const hasSensor = session.diameterIg?.some(Number.isFinite)
  const showingSensor = source === 'sensor' && hasSensor
  const layers = liveLayers(traces)
  const overlaying = traces != null
  const mixing = layers.length > 1
  const trace = showingSensor ? session.diameterIg : session.diameter
  const value = overlaying ? preferredValue(layers, cursor) : trace?.[cursor]
  const known = Number.isFinite(value)
  const shown = session.t[cursor] ?? session.t[0]
  const total = count + 13
  const mid = total >> 1
  const focus = Math.min(total - 1, Math.max(0, mid + Math.round(offset / DIAMETER_ROW_PX)))
  const active = filter && marks ? marks[filter] : null
  const bars = []
  for (let i = 0; i < total; i++) {
    const time = shown + (i - mid) * DIAMETER_STEP_S
    const index = nearestIndex(session.t, time)
    if (overlaying) {
      const row = layers.map((item) => {
        const { knownSample, length } = sampleLength(item.values?.[index], item.min ?? 0)
        return { name: item.name, color: item.color, length, knownSample }
      }).filter((item) => item.knownSample).sort((a, b) => b.length - a.length)
      bars.push({ time, layers: row, zero: row.length === 0 })
      continue
    }
    const sample = trace?.[index]
    const knownSample = Number.isFinite(sample) && sample > 0
    const u = knownSample ? Math.min(1, sample / DIAMETER_FULL_MM) : 0
    const hit = active
      ? (filter === 'target' ? active[index] === 1 : flaggedNear(session.t, active, index, DIAMETER_STEP_S / 2))
      : false
    bars.push({ time, length: Math.round(8 + u * 80), zero: !knownSample, kind: hit ? filter : '' })
  }
  return (
    <aside
      ref={gaugeRef}
      className={`diameter-gauge${onFilter ? ' filterable' : ''}${showingSensor ? ' sensor' : ''}${overlaying ? ' layered' : ''}${filterOpen ? ' menu-open' : ''}`}
      role="slider"
      tabIndex={0}
      aria-label="Session time"
      aria-valuemin={session.t[0]}
      aria-valuemax={session.t[session.t.length - 1]}
      aria-valuenow={Number(shown.toFixed(1))}
      aria-valuetext={known ? `${value.toFixed(2)} mm${overlaying ? '' : (showingSensor ? ' sensor' : ' camera')}` : 'no diameter'}
      onKeyDown={onKeyDown}
    >
      {onFilter && (
        <span
          className="diameter-filter"
          ref={filterRef}
          onPointerDown={(event) => event.stopPropagation()}
          onKeyDown={(event) => event.stopPropagation()}
        >
          <button
            type="button"
            className={`diameter-filter-btn${filter ? ` active ${filter}` : ''}${filterOpen ? ' open' : ''}`}
            aria-label="Filter diameter"
            aria-expanded={filterOpen}
            aria-haspopup="menu"
            onClick={(event) => {
              event.stopPropagation()
              setFilterOpen((open) => !open)
            }}
          >
            <svg viewBox="0 0 16 16" aria-hidden="true">
              {/* adjustment sliders */}
              <path d="M2 5h6.2M11.8 5H14M2 11h2.2M7.8 11H14" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
              <path d="M8.2 5a1.8 1.8 0 1 0 3.6 0 1.8 1.8 0 1 0-3.6 0M4.2 11a1.8 1.8 0 1 0 3.6 0 1.8 1.8 0 1 0-3.6 0" fill="none" stroke="currentColor" strokeWidth="1.3" />
            </svg>
          </button>
          {filterOpen && (
            <span className="diameter-filter-pop" role="menu">
              {FILTERS.map((item) => {
                const disabled = item.id === 'target' && marks && !marks.hasSetpoint
                const on = filter === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="menuitemradio"
                    aria-checked={on}
                    className={`diameter-filter-item${on ? ' active' : ''}`}
                    disabled={disabled}
                    onClick={(event) => {
                      event.stopPropagation()
                      onFilter(on ? null : item.id)
                      setFilterOpen(false)
                    }}
                  >
                    <span className="diameter-filter-copy">
                      <span className="diameter-filter-name">{item.label}</span>
                      <span className="diameter-filter-meta">{filterDetail(item.id, marks)}</span>
                    </span>
                  </button>
                )
              })}
            </span>
          )}
        </span>
      )}
      <span className="diameter-gauge-head">
        <span className="diameter-gauge-label">{overlaying ? 'Diameter' : hasCamera && hasSensor ? (showingSensor ? 'Sensor' : 'Camera') : 'Diameter'}</span>
        {overlaying && layers.length > 0 && (
          <span className="diameter-gauge-key">
            {layers.map((item) => (
              <span key={item.name} className="diameter-gauge-swatch" style={{ background: item.color }} title={item.name} />
            ))}
          </span>
        )}
        {!overlaying && hasCamera && hasSensor && (
          <button
            type="button"
            className="diameter-gauge-switch"
            aria-label={showingSensor ? 'Show camera diameter' : 'Show sensor diameter'}
            onPointerDown={(event) => event.stopPropagation()}
            onClick={(event) => {
              event.stopPropagation()
              setSource(showingSensor ? 'camera' : 'sensor')
            }}
          >
            <svg viewBox="0 0 10 10" aria-hidden="true">
              <path d="M3.2 1.6 6.8 5 3.2 8.4" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
      </span>
      <span
        className={`diameter-gauge-bars${scrubbing ? ' scrubbing' : ''}`}
        ref={boxRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={finishDrag}
        onPointerCancel={finishDrag}
      >
        <span className="diameter-gauge-tape" style={{ transform: `translateY(${-offset}px)` }}>
          {bars.map((bar, i) => (
            <button
              key={i}
              type="button"
              className={i === focus ? 'diameter-gauge-row now' : 'diameter-gauge-row'}
              tabIndex={-1}
              data-time={bar.time}
            >
              {bar.layers ? (
                <span className={`diameter-gauge-stack${mixing ? ' mix' : ''}`}>
                  {bar.layers.map((layer) => (
                    <span key={layer.name} className={['diameter-gauge-bar', 'layer', i === focus ? 'now' : ''].filter(Boolean).join(' ')} style={{ width: layer.length, background: layer.color }} />
                  ))}
                  {bar.zero && <span className="diameter-gauge-bar zero" style={{ width: 8 }} />}
                </span>
              ) : (
                <span className={['diameter-gauge-bar', bar.kind, i === focus ? 'now' : '', bar.zero && !bar.kind ? 'zero' : ''].filter(Boolean).join(' ')} style={{ width: bar.length }} />
              )}
            </button>
          ))}
        </span>
        <span className="diameter-gauge-guide" />
      </span>
      <span className="diameter-gauge-value">{known ? `${value.toFixed(2)} mm` : '—'}</span>
    </aside>
  )
}
