import { useEffect, useRef, useState } from 'react'
import { STEP_ORDER, STEP_TYPES, stepSummary } from '../workflows.js'

// Width of one step on the lane: node (168) + the gap after it (44); a row starts with a 28 px lead
const SLOT_W = 212
const LEAD_W = 28
const TURN_W = 34 // room for the U turn on each side

// A workflow is a line of steps laid out as a serpentine: rows as wide as the canvas allows, every other row running
// right to left, joined by U turns. "+" between steps inserts one, drag a step onto a gap to move it.
export default function WorkflowCanvas({ steps, selected, status, onSelect, onInsert, onRemove, onMove }) {
  const [palette, setPalette] = useState(null)   // index where a new step would go
  const [dragging, setDragging] = useState(null)
  const [over, setOver] = useState(null)
  const [width, setWidth] = useState(0)
  const scroller = useRef(null)

  useEffect(() => {
    const el = scroller.current
    if (!el) return undefined
    const observer = new ResizeObserver(() => setWidth(el.clientWidth))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const insert = (index, type) => { onInsert(index, STEP_TYPES[type].make()); setPalette(null) }
  const perRow = Math.max(1, Math.floor((width - 32 - 2 * TURN_W - LEAD_W) / SLOT_W))
  const rows = []
  for (let i = 0; i < Math.max(steps.length, 1); i += perRow) rows.push(i)
  const laneW = LEAD_W + Math.min(perRow, Math.max(steps.length, 1)) * SLOT_W

  const gap = (i) => (
    <Gap
      index={i + 1}
      last={i === steps.length - 1}
      open={palette === i + 1}
      hot={over === i + 1 && dragging !== null}
      onOpen={() => setPalette(palette === i + 1 ? null : i + 1)}
      onPick={(type) => insert(i + 1, type)}
      onDragOver={(e) => { e.preventDefault(); setOver(i + 1) }}
      onDrop={(e) => { e.preventDefault(); if (dragging !== null) onMove(dragging, i + 1); setDragging(null); setOver(null) }}
    />
  )

  return (
    <div className="wf-canvas" ref={scroller} onClick={(e) => { if (e.target === scroller.current) { onSelect(null); setPalette(null) } }}>
      <div className="wf-lane" style={{ width: laneW }}>
        {rows.map((from, r) => {
          const rev = r % 2 === 1
          const more = from + perRow < steps.length
          return (
            <div key={from} className={`wf-row${rev ? ' rev' : ''}`}>
              {r === 0
                ? <Gap index={0} first open={palette === 0} onOpen={() => setPalette(palette === 0 ? null : 0)} onPick={(type) => insert(0, type)} hot={over === 0 && dragging !== null}
                    onDragOver={(e) => { e.preventDefault(); setOver(0) }}
                    onDrop={(e) => { e.preventDefault(); if (dragging !== null) onMove(dragging, 0); setDragging(null); setOver(null) }} />
                : <span className="wf-lead" aria-hidden="true"><span className="wf-wire" /></span>}
              {steps.slice(from, from + perRow).map((step, k) => {
                const i = from + k
                return (
                  <div key={i} className="wf-slot">
                    <Node
                      step={step}
                      index={i}
                      selected={selected === i}
                      state={status?.[i]}
                      onSelect={() => { onSelect(i); setPalette(null) }}
                      onRemove={() => onRemove(i)}
                      dragging={dragging === i}
                      onDragStart={() => setDragging(i)}
                      onDragEnd={() => { setDragging(null); setOver(null) }}
                    />
                    {gap(i)}
                  </div>
                )
              })}
              {more && <span className="wf-turn" aria-hidden="true" />}
              {steps.length === 0 && <p className="wf-empty">No steps. Add the first one with +.</p>}
            </div>
          )
        })}
      </div>
    </div>
  )
}

function Node({ step, index, selected, state, onSelect, onRemove, dragging, onDragStart, onDragEnd }) {
  const meta = STEP_TYPES[step.type] || { label: step.type, group: 'flow' }
  return (
    <div
      className={`wf-node ${meta.group}${selected ? ' selected' : ''}${state ? ` ${state}` : ''}${dragging ? ' dragging' : ''}`}
      role="button"
      tabIndex={0}
      draggable
      onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; onDragStart() }}
      onDragEnd={onDragEnd}
      onClick={onSelect}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect() } if (e.key === 'Delete') onRemove() }}
      title={meta.hint}
    >
      <div className="wf-node-head">
        <span className="wf-node-index">{index + 1}</span>
        <span className="wf-node-type">{meta.label}</span>
        {state && <span className={`wf-node-state ${state}`}>{{ running: 'running', done: 'done', error: 'error' }[state]}</span>}
        <button type="button" className="wf-node-x" aria-label="Remove step" title="Remove step" onClick={(e) => { e.stopPropagation(); onRemove() }}>×</button>
      </div>
      <div className="wf-node-summary">{stepSummary(step)}</div>
    </div>
  )
}

function Gap({ index, first, last, open, hot, onOpen, onPick, onDragOver, onDrop }) {
  return (
    <div className={`wf-gap${first ? ' first' : ''}${last ? ' last' : ''}${hot ? ' hot' : ''}`} onDragOver={onDragOver} onDrop={onDrop} onDragEnter={onDragOver}>
      <span className="wf-wire" aria-hidden="true" />
      <button type="button" className={`wf-plus${open ? ' on' : ''}`} aria-label={`Insert a step at position ${index + 1}`} title="Insert a step here" onClick={(e) => { e.stopPropagation(); onOpen() }}>+</button>
      {open && (
        <div className="wf-palette" onClick={(e) => e.stopPropagation()}>
          {STEP_ORDER.map((type) => (
            <button key={type} type="button" className={`wf-palette-item ${STEP_TYPES[type].group}`} onClick={() => onPick(type)}>
              <span className="wf-palette-label">{STEP_TYPES[type].label}</span>
              <span className="wf-palette-hint">{STEP_TYPES[type].hint}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
