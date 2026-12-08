import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { STEP_ORDER, STEP_TYPES, stepSummary } from '../workflows.js'

// Node graph of a workflow: square nodes with the icon of their step, wired by curves on a canvas that pans
// and zooms. Steps still run in order: left to right along a row, a new row every PER_ROW steps, joined by a long curve.
// Agent steps sit a little higher and fault steps a little lower, so the wire bends where the workflow changes hands.
const NODE = 72              // node square
const DX = 210               // from one node to the next on a row
const DY = 280               // from one row to the next
const PER_ROW = 5
const LIFT = { agent: -38, fault: 38 }

// 24 x 24 stroke icons, one per step type
const ICONS = {
  connect: 'M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5',
  set: 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M13 4v4M7 10v4M15 16v4',
  loops: 'M20 11a8 8 0 0 0-14.3-4.9L4 8M4 4v4h4M4 13a8 8 0 0 0 14.3 4.9L20 16M20 20v-4h-4',
  wait: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2',
  phase: 'M5 21V4M5 4h11l-2 4 2 4H5',
  inject: 'M13 2 4 14h7l-1 8 9-12h-7z',
  trigger: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4',
  agent: 'M4 5h16v11H9l-5 4zM8 9h8M8 12h5',
  act: 'M8 5v14l11-7z',
  evaluate: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.5l2.7 2.7L16 9.5',
  disconnect: 'M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5M3 3l18 18',
}

function Icon({ type }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="wf-node-icon">
      <path d={ICONS[type] || 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z'} />
    </svg>
  )
}

// Top left corner of each node
function layout(steps) {
  return steps.map((step, i) => {
    const group = STEP_TYPES[step.type]?.group
    const row = Math.floor(i / PER_ROW), col = i % PER_ROW
    // every other node of a row shifts a few pixels too, so a row of equal steps still reads as a hand-drawn line
    return { x: 80 + col * DX, y: 80 + row * DY + (LIFT[group] || 0) + (col % 2 ? 10 : -10) }
  })
}

// Lowest node top of the row of step i
const rowLow = (at, i) => {
  const row = Math.floor(i / PER_ROW)
  return Math.max(...at.slice(row * PER_ROW, row * PER_ROW + PER_ROW).map((p) => p.y))
}

const out = (p) => [p.x + NODE, p.y + NODE / 2]
const inn = (p) => [p.x, p.y + NODE / 2]

// Wire between two ports: an S curve; one that goes back to start a new row swings below the row it leaves, under
// the names and summaries of its lowest step (low = the lowest node top of that row)
const LABELS = 62
function wire(a, b, low = 0) {
  const [x1, y1] = a, [x2, y2] = b
  if (x2 > x1) {
    const bend = Math.max(40, (x2 - x1) / 2)
    return { d: `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`, mid: [(x1 + x2) / 2, (y1 + y2) / 2] }
  }
  const drop = Math.max((y1 + y2) / 2, low + NODE + LABELS + 16)
  return {
    d: `M${x1},${y1} C${x1 + 120},${y1} ${x1 + 120},${drop} ${x1 - 40},${drop} L${x2 + 40},${drop} C${x2 - 120},${drop} ${x2 - 120},${y2} ${x2},${y2}`,
    mid: [(x1 + x2) / 2, drop],
  }
}

export default function WorkflowCanvas({ steps, selected, status, onSelect, onInsert, onRemove, onMove }) {
  const [palette, setPalette] = useState(null)   // index where a new step would go
  const [dragging, setDragging] = useState(null)
  const [over, setOver] = useState(null)
  const [view, setView] = useState(null)         // { k, x, y, fit }; fit = follows the content until the user moves it
  const host = useRef(null)
  const pan = useRef(null)
  const viewRef = useRef(view)
  viewRef.current = view
  const plusRefs = useRef({})
  const [palAt, setPalAt] = useState(null)      // screen position of the open palette

  const at = layout(steps)
  const last = at[at.length - 1]
  // Size of the drawing, for fitting it in the view
  const bounds = at.length
    ? { x: 40, y: Math.min(...at.map((p) => p.y)) - 30, w: Math.max(...at.map((p) => p.x)) + NODE + 120 - 40, h: Math.max(...at.map((p) => p.y)) + NODE + 90 - (Math.min(...at.map((p) => p.y)) - 30) }
    : { x: 0, y: 0, w: 400, h: 240 }

  const fit = useCallback(() => {
    const el = host.current
    if (!el || !el.clientWidth) return
    const k = Math.max(0.35, Math.min(1.1, (el.clientWidth - 60) / bounds.w, (el.clientHeight - 90) / bounds.h))
    setView({ fit: true, k, x: (el.clientWidth - bounds.w * k) / 2 - bounds.x * k, y: (el.clientHeight - bounds.h * k) / 2 - bounds.y * k - 16 })
  }, [bounds.w, bounds.h, bounds.x, bounds.y])

  // Fit on open and whenever the drawing or the canvas changes size, until the user zooms or pans
  useLayoutEffect(() => { if (!view || view.fit) fit() }, [fit]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = host.current
    if (!el) return undefined
    const observer = new ResizeObserver(() => { if (!viewRef.current || viewRef.current.fit) fit() })
    observer.observe(el)
    return () => observer.disconnect()
  }, [fit])

  const zoomAt = (px, py, factor) => setView((v) => {
    if (!v) return v
    const k = Math.max(0.25, Math.min(2.5, v.k * factor)), r = k / v.k
    return { k, x: px - (px - v.x) * r, y: py - (py - v.y) * r }
  })
  const zoomCenter = (factor) => { const el = host.current; zoomAt(el.clientWidth / 2, el.clientHeight / 2, factor) }

  // Wheel zooms around the pointer (pinch arrives as a ctrl wheel); a sideways trackpad swipe pans
  useEffect(() => {
    const el = host.current
    if (!el) return undefined
    const onWheel = (e) => {
      if (e.target.closest('.wf-palette')) return
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1
      if (!e.ctrlKey && Math.abs(e.deltaX) > Math.abs(e.deltaY)) { setView((v) => v && { k: v.k, x: v.x - e.deltaX * unit, y: v.y }); return }
      const step = Math.max(-80, Math.min(80, e.deltaY * unit))
      zoomAt(e.clientX - rect.left, e.clientY - rect.top, Math.exp(-step * (e.ctrlKey ? 0.01 : 0.002)))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  // Dragging the background pans; a click on it (no drag) clears the selection
  const onPointerDown = (e) => {
    if (e.button !== 0 || e.target.closest('.wf-node, .wf-plus, .wf-palette, .wf-controls') || !view) return
    pan.current = { id: e.pointerId, x: e.clientX, y: e.clientY, from: view, moved: false }
    host.current.setPointerCapture(e.pointerId)
  }
  const onPointerMove = (e) => {
    const p = pan.current
    if (!p || p.id !== e.pointerId) return
    const dx = e.clientX - p.x, dy = e.clientY - p.y
    if (!p.moved && Math.hypot(dx, dy) < 3) return
    p.moved = true
    host.current.classList.add('panning')
    setView({ k: p.from.k, x: p.from.x + dx, y: p.from.y + dy })
  }
  const onPointerUp = (e) => {
    const p = pan.current
    if (!p || p.id !== e.pointerId) return
    pan.current = null
    host.current.classList.remove('panning')
    if (!p.moved) { onSelect(null); setPalette(null) }
  }

  // The step palette lives on the top layer of the page (portal), next to its "+": above every node and control,
  // at its normal size whatever the zoom, and above the "+" when there is no room under it
  useLayoutEffect(() => {
    if (palette === null) { setPalAt(null); return }
    const button = plusRefs.current[palette]
    if (!button) return
    const r = button.getBoundingClientRect()
    const W = 270, H = 340
    const left = Math.max(8, Math.min(window.innerWidth - W - 8, r.left + r.width / 2 - W / 2))
    const top = r.bottom + 6 + H > window.innerHeight - 8 ? Math.max(8, r.top - 6 - H) : r.bottom + 6
    setPalAt({ left, top })
  }, [palette, view, steps.length])
  useEffect(() => {
    if (palette === null) return undefined
    const away = (e) => { if (!e.target.closest('.wf-palette, .wf-plus')) setPalette(null) }
    const key = (e) => { if (e.key === 'Escape') setPalette(null) }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key)
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', key) }
  }, [palette])

  const insert = (index, type) => { onInsert(index, STEP_TYPES[type].make()); setPalette(null) }
  const drop = (index) => (e) => { e.preventDefault(); if (dragging !== null) onMove(dragging, index); setDragging(null); setOver(null) }

  // "+" spots: before the first step, on every wire, after the last step
  const spots = []
  if (at.length) {
    const [x, y] = inn(at[0])
    spots.push({ index: 0, x: x - 44, y, stub: `M${x - 30},${y} L${x},${y}` })
    for (let i = 0; i + 1 < at.length; i++) spots.push({ index: i + 1, ...pointOf(wire(out(at[i]), inn(at[i + 1]), rowLow(at, i)).mid) })
    const [lx, ly] = out(last)
    spots.push({ index: at.length, x: lx + 56, y: ly, stub: `M${lx},${ly} L${lx + 40},${ly}` })
  } else {
    spots.push({ index: 0, x: 200, y: 120 })
  }

  const v = view || { k: 1, x: 0, y: 0 }
  return (
    <div
      className="wf-canvas"
      ref={host}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
    >
      <div className="wf-stage" style={{ transform: `translate(${v.x}px, ${v.y}px) scale(${v.k})` }}>
        <svg className="wf-wires" width="1" height="1" aria-hidden="true">
          {at.slice(1).map((p, i) => {
            const w = wire(out(at[i]), inn(p), rowLow(at, i))
            const done = status?.[i] === 'done' && status?.[i + 1]
            return <path key={i} d={w.d} className={`wf-curve${done ? ' live' : ''}`} />
          })}
          {spots.filter((s) => s.stub).map((s) => <path key={`stub${s.index}`} d={s.stub} className="wf-curve stub" />)}
          {at.map((p, i) => (
            <g key={i}>
              {i > 0 && <rect x={p.x - 4} y={p.y + NODE / 2 - 6} width="6" height="12" rx="1.5" className="wf-port in" />}
              <circle cx={p.x + NODE} cy={p.y + NODE / 2} r="5.5" className="wf-port" />
            </g>
          ))}
        </svg>

        {steps.map((step, i) => (
          <Node
            key={i}
            step={step}
            index={i}
            at={at[i]}
            selected={selected === i}
            state={status?.[i]}
            onSelect={() => { onSelect(i); setPalette(null) }}
            onRemove={() => onRemove(i)}
            dragging={dragging === i}
            onDragStart={() => setDragging(i)}
            onDragEnd={() => { setDragging(null); setOver(null) }}
          />
        ))}

        {spots.map((s) => (
          <div
            key={`plus${s.index}`}
            className={`wf-plus-at${dragging !== null ? ' droppable' : ''}${over === s.index && dragging !== null ? ' hot' : ''}${s.index === at.length || !at.length ? ' end' : ''}`}
            style={{ left: s.x, top: s.y }}
            onDragOver={(e) => { e.preventDefault(); setOver(s.index) }}
            onDragEnter={(e) => { e.preventDefault(); setOver(s.index) }}
            onDrop={drop(s.index)}
          >
            <button type="button" ref={(el) => { plusRefs.current[s.index] = el }} className={`wf-plus${palette === s.index ? ' on' : ''}`} aria-haspopup="menu" aria-expanded={palette === s.index} aria-label={`Insert a step at position ${s.index + 1}`} title="Insert a step here"
              onClick={(e) => { e.stopPropagation(); setPalette(palette === s.index ? null : s.index) }}>+</button>
            {palette === s.index && palAt && createPortal(
              <div className="wf-palette" role="menu" style={palAt} onPointerDown={(e) => e.stopPropagation()} onClick={(e) => e.stopPropagation()}>
                {STEP_ORDER.map((type) => (
                  <button key={type} type="button" className={`wf-palette-item ${STEP_TYPES[type].group}`} onClick={() => insert(s.index, type)}>
                    <span className="wf-palette-icon"><Icon type={type} /></span>
                    <span className="wf-palette-text">
                      <span className="wf-palette-label">{STEP_TYPES[type].label}</span>
                      <span className="wf-palette-hint">{STEP_TYPES[type].hint}</span>
                    </span>
                  </button>
                ))}
              </div>,
              document.body,
            )}
          </div>
        ))}
        {!steps.length && <p className="wf-empty" style={{ left: 240, top: 104 }}>No steps yet: add the first one with +.</p>}
      </div>

      <div className="wf-controls" role="toolbar" aria-label="Canvas view">
        <button type="button" title="Fit to view" aria-label="Fit to view" onClick={fit}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" /></svg>
        </button>
        <button type="button" title="Zoom in" aria-label="Zoom in" onClick={() => zoomCenter(1.2)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5 20 20M10.5 7.5v6M7.5 10.5h6" /></svg>
        </button>
        <button type="button" title="Zoom out" aria-label="Zoom out" onClick={() => zoomCenter(1 / 1.2)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5 20 20M7.5 10.5h6" /></svg>
        </button>
        <button type="button" title="Actual size" aria-label="Actual size" onClick={() => zoomCenter(1 / (view?.k || 1))}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12a7 7 0 1 0 2-5M5 4v4h4" /></svg>
        </button>
      </div>
    </div>
  )
}

const pointOf = ([x, y]) => ({ x, y })

function Node({ step, index, at, selected, state, onSelect, onRemove, dragging, onDragStart, onDragEnd }) {
  const meta = STEP_TYPES[step.type] || { label: step.type, group: 'flow' }
  return (
    <div
      className={`wf-node ${meta.group}${selected ? ' selected' : ''}${state ? ` ${state}` : ''}${dragging ? ' dragging' : ''}`}
      style={{ left: at.x, top: at.y }}
      role="button"
      tabIndex={0}
      draggable
      onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; onDragStart() }}
      onDragEnd={onDragEnd}
      onClick={onSelect}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect() } if (e.key === 'Delete') onRemove() }}
      title={meta.hint}
    >
      <div className="wf-node-box">
        <Icon type={step.type} />
        <span className="wf-node-index">{index + 1}</span>
        {state && <span className={`wf-node-state ${state}`} title={state} aria-label={state} />}
        <button type="button" className="wf-node-x" aria-label="Remove step" title="Remove step" onClick={(e) => { e.stopPropagation(); onRemove() }}>×</button>
      </div>
      <span className="wf-node-type">{meta.label}</span>
      <span className="wf-node-summary">{stepSummary(step)}</span>
    </div>
  )
}
