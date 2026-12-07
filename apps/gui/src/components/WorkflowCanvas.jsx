import { useRef, useState } from 'react'
import { STEP_ORDER, STEP_TYPES, stepSummary } from '../workflows.js'

// A workflow is a line of steps: nodes left to right, a connector between each pair, "+" to insert, drag to reorder
export default function WorkflowCanvas({ steps, selected, status, onSelect, onInsert, onRemove, onMove }) {
  const [palette, setPalette] = useState(null)   // index where a new step would go
  const [dragging, setDragging] = useState(null)
  const [over, setOver] = useState(null)
  const scroller = useRef(null)

  const insert = (index, type) => { onInsert(index, STEP_TYPES[type].make()); setPalette(null) }

  return (
    <div className="wf-canvas" ref={scroller} onClick={(e) => { if (e.target === scroller.current) { onSelect(null); setPalette(null) } }}>
      <div className="wf-lane">
        <Gap index={0} first open={palette === 0} onOpen={() => setPalette(palette === 0 ? null : 0)} onPick={(type) => insert(0, type)} hot={over === 0 && dragging !== null} />
        {steps.map((step, i) => (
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
          </div>
        ))}
        {steps.length === 0 && <p className="wf-empty">No steps. Add the first one with +.</p>}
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
