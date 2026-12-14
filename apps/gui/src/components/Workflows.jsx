import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import WorkflowCanvas from './WorkflowCanvas.jsx'
import WorkflowStepEditor, { Field, Num, Select } from './WorkflowStepEditor.jsx'
import {
  MACHINES, activeWorkflow, cloneWorkflow, deleteWorkflow, describeEvent, listRuns, listWorkflows, newWorkflow, readWorkflow,
  runWorkflow, saveWorkflow, stopWorkflow, validateWorkflow, workflowEvents,
} from '../workflows.js'

function formatWhen(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

const fileOf = (name) => `${String(name || 'workflow').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 48) || 'workflow'}.json`

// The Workflows tab of the AI view: a centered list of saved workflows (past runs are in Results); opening one shows its canvas,
// step editor and run log as a sub view
const BOTTOM_KEY = 'workflow-bottom-height'

export default function Workflows({ providers }) {
  const [list, setList] = useState(null)
  const [open, setOpen] = useState(null)         // {source, file} of the loaded workflow (null: unsaved new one)
  const [definition, setDefinition] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [selected, setSelected] = useState(null)
  const [errors, setErrors] = useState(null)
  const [message, setMessage] = useState('')
  const [run, setRun] = useState(null)           // {id, events: [], status: {index: state}, done, verdict}
  // Height of the bottom bar, dragged from its top edge (null: as tall as its content); remembered between sessions
  const [bottomH, setBottomH] = useState(() => { try { return Number(localStorage.getItem(BOTTOM_KEY)) || null } catch { return null } })
  const bottomRef = useRef(null)
  const dragBottom = (event) => {
    const bar = bottomRef.current
    if (!bar) return
    event.preventDefault()
    const startY = event.clientY
    const startH = bar.getBoundingClientRect().height
    const room = bar.parentElement.getBoundingClientRect().height - 160 // keeps the top bar and some canvas visible
    let next = startH
    const move = (e) => { next = Math.round(Math.min(Math.max(startH + startY - e.clientY, 60), room)); setBottomH(next) }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      document.body.classList.remove('wf-resizing')
      try { localStorage.setItem(BOTTOM_KEY, String(next)) } catch { /* private mode */ }
    }
    document.body.classList.add('wf-resizing')
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  const resetBottom = () => { setBottomH(null); try { localStorage.removeItem(BOTTOM_KEY) } catch { /* private mode */ } }
  const source = useRef(null)

  const refresh = useCallback(() => listWorkflows().then((data) => setList(data.workflows || [])).catch(() => setList([])), [])

  useEffect(() => { refresh() }, [refresh])

  // A run started before this tab was opened (or before a reload) is picked up again
  useEffect(() => {
    activeWorkflow().then((data) => { if (data.id) follow(data.id) }).catch(() => {})
    return () => { source.current?.close() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Step states belong to the steps as they ran: an edit moves the indices, so a finished run's states are cleared
  const edit = (next) => { setDefinition(next); setDirty(true); setErrors(null); setRun((prev) => (prev?.done ? { ...prev, status: {} } : prev)) }
  const editStep = (index, step) => edit({ ...definition, steps: definition.steps.map((s, i) => (i === index ? step : s)) })
  const insertStep = (index, step) => { edit({ ...definition, steps: [...definition.steps.slice(0, index), step, ...definition.steps.slice(index)] }); setSelected(index) }
  const removeStep = (index) => { edit({ ...definition, steps: definition.steps.filter((_, i) => i !== index) }); setSelected(null) }
  const moveStep = (from, to) => {
    if (from === to || from + 1 === to) return
    const steps = [...definition.steps]
    const [step] = steps.splice(from, 1)
    steps.splice(to > from ? to - 1 : to, 0, step)
    edit({ ...definition, steps })
    setSelected(to > from ? to - 1 : to)
  }

  const load = async (row) => {
    if (dirty && !window.confirm('Discard the unsaved changes of the open workflow?')) return
    try {
      const data = await readWorkflow(row.source, row.file)
      setDefinition(data.definition); setOpen({ source: row.source, file: row.file }); setDirty(false); setSelected(null); setErrors(null); setMessage('')
      setRun((prev) => (prev?.done ? null : prev))
    } catch (error) { setMessage(error.message) }
  }
  const create = () => {
    if (dirty && !window.confirm('Discard the unsaved changes of the open workflow?')) return
    setDefinition(newWorkflow()); setOpen(null); setDirty(true); setSelected(null); setErrors(null); setMessage('')
  }
  const save = async (asCopy = false) => {
    const file = open?.source === 'project' && !asCopy ? open.file : fileOf(definition.name)
    const data = await saveWorkflow(definition, file)
    if (!data.ok) { setErrors(data.errors || [data.error]); return false }
    setOpen({ source: 'project', file: data.file }); setDirty(false); setErrors([]); setList(data.workflows); setMessage(`Saved as ${data.file}`)
    return true
  }
  const check = async () => {
    const data = await validateWorkflow(definition)
    setErrors(data.errors || [])
    setMessage(data.ok ? 'The workflow is valid.' : '')
  }
  const remove = async () => {
    if (!open || open.source !== 'project' || !window.confirm(`Delete ${open.file}?`)) return
    const data = await deleteWorkflow(open.file)
    setList(data.workflows || []); setDefinition(null); setOpen(null); setDirty(false); setSelected(null)
  }

  const follow = (id) => {
    source.current?.close()
    setRun({ id, events: [], status: {}, done: false, verdict: null })
    const es = workflowEvents(id)
    source.current = es
    es.onmessage = (event) => {
      let msg
      try { msg = JSON.parse(event.data) } catch { return }
      setRun((prev) => {
        if (!prev || prev.id !== id) return prev
        const status = { ...prev.status }
        if (typeof msg.step === 'number' && msg.step >= 0) {
          if (msg.status === 'start') status[msg.step] = 'running'
          else if (msg.status === 'done') status[msg.step] = 'done'
          else if (msg.status === 'error') status[msg.step] = 'error'
        }
        if (msg.status === 'error' || msg.status === 'invalid' || msg.status === 'stopped') for (const k of Object.keys(status)) if (status[k] === 'running') status[k] = 'error'
        const text = describeEvent(msg)
        const events = text ? [...prev.events, { t: msg.t_wall, text, bad: /refused|Error|wrong|did not|never/.test(text) }] : prev.events
        const done = Boolean(msg.end) || msg.exit !== undefined || prev.done
        return { ...prev, status, events, done, verdict: msg.end ? msg.verdict : prev.verdict, saved: msg.end ? msg.saved : prev.saved }
      })
      if (msg.end || msg.exit !== undefined) es.close()
    }
    es.onerror = () => { es.close(); setRun((prev) => (prev && prev.id === id ? { ...prev, done: true } : prev)) }
  }

  const start = async () => {
    setMessage('')
    if (dirty || !open) { if (!(await save())) return }
    const target = open?.source === 'project' && !dirty ? open : { source: 'project', file: fileOf(definition.name) }
    try {
      const data = await runWorkflow(target.source, target.file)
      if (!data.ok) { setMessage(data.error); return }
      follow(data.id)
    } catch (error) { setMessage(error.message) }
  }
  const stop = () => { if (run?.id) stopWorkflow(run.id).catch(() => {}) }

  const running = Boolean(run && !run.done)
  const loadedProviders = useMemo(() => [...(providers || []).filter((p) => p.loaded), { id: 'fake', label: 'Fake (rehearsal, no model)', model_ids: [] }], [providers])
  const provider = loadedProviders.find((p) => p.id === definition?.agent?.provider)
  const providerOptions = useMemo(() => {
    const rows = loadedProviders.map((p) => [p.id, p.label])
    if (definition?.agent?.provider && !loadedProviders.some((p) => p.id === definition.agent.provider)) rows.unshift([definition.agent.provider, `${definition.agent.provider} (no key saved)`])
    return rows
  }, [loadedProviders, definition])

  // Leaving the open workflow goes back to the list; a run keeps going and stays visible there
  const close = () => {
    if (dirty && !window.confirm('Discard the unsaved changes of the open workflow?')) return
    setDefinition(null); setOpen(null); setDirty(false); setSelected(null); setErrors(null); setMessage('')
  }

  // The list: saved workflows and a run in progress, in a centered column
  if (!definition) {
    return (
      <div className="wf-home">
        <div className="ai-heading-row">
          <h2 className="ai-heading">Workflows</h2>
          <button type="button" className="ai-btn primary" onClick={create}>New</button>
        </div>
        <p className="ai-check-detail wf-intro">A workflow connects the FrED to its twin, sends the inputs, injects a fault and tells the agent only that something failed. Open one to edit its steps on the canvas.</p>
        {message && <p className="ai-note">{message}</p>}
        {list === null && <p className="ai-check-detail">Loading…</p>}
        {list && ['project', 'examples'].map((src) => {
          const rows = list.filter((row) => row.source === src)
          if (!rows.length && src === 'examples') return null
          return (
            <div key={src} className="wf-group">
              <h3 className="ai-subheading">{src === 'project' ? 'In this project' : 'Examples'}</h3>
              {!rows.length && <p className="ai-check-detail">None saved yet. Open an example or press New, then Save.</p>}
              {rows.map((row) => (
                <button key={`${row.source}/${row.file}`} type="button" className="wf-item" onClick={() => load(row)}>
                  <span className="wf-item-name">{row.name}</span>
                  <span className="ai-check-detail">{row.steps.length} steps · {row.agent?.provider || '?'}{row.agent?.model ? ` · ${row.agent.model}` : ''}</span>
                  <span className="wf-item-open" aria-hidden="true">›</span>
                </button>
              ))}
            </div>
          )
        })}

        {run && <RunPanel run={run} running={running} />}

      </div>
    )
  }

  // The open workflow, as a sub view: one bar (back, name, machine, agent, actions) over a canvas that fills the
  // rest of the page, with the step editor and the run log in a bar under it
  return (
    <div className="wf-sub">
      <div className="wf-subbar">
        <button type="button" className="wf-back" onClick={close} title="Back to the workflows">
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
          Workflows
        </button>
        <span className="wf-crumb-sep">/</span>
        <input className="ai-input wf-name" value={definition.name || ''} placeholder="New workflow" aria-label="Workflow name" onChange={(e) => edit({ ...definition, name: e.target.value })} />
        {open?.source === 'examples' && <span className="ai-muted">example</span>}
        {dirty && <span className="ai-muted">unsaved</span>}
        <span className="wf-subbar-sep" aria-hidden="true" />
        <Select value={definition.machine || 'fred3'} onChange={(v) => edit({ ...definition, machine: v })} options={MACHINES.map((m) => [m, `machine ${m}`])} />
        <Select value={definition.agent?.provider || 'fake'} onChange={(v) => edit({ ...definition, agent: { ...definition.agent, provider: v, model: v === 'fake' ? '' : definition.agent?.model || '' } })} options={providerOptions} />
        {definition.agent?.provider !== 'fake' && (provider?.model_ids?.length
          ? <Select value={definition.agent?.model || ''} placeholder="model" onChange={(v) => edit({ ...definition, agent: { ...definition.agent, model: v } })} options={provider.model_ids} />
          : <input className="ai-input wf-model" value={definition.agent?.model || ''} placeholder="model id" spellCheck={false} onChange={(e) => edit({ ...definition, agent: { ...definition.agent, model: e.target.value } })} />)}
        <span className="wf-spacer" />
        <button type="button" className="ai-btn" onClick={check}>Validate</button>
        <button type="button" className="ai-btn" disabled={!dirty && open?.source === 'project'} onClick={() => save(false)}>{open?.source === 'examples' ? 'Save a copy' : 'Save'}</button>
        {open?.source === 'project' && <button type="button" className="ai-btn" onClick={remove}>Delete</button>}
        {!running && <button type="button" className="ai-btn primary" onClick={start}>Run</button>}
        {running && <button type="button" className="ai-btn danger" onClick={stop}>Stop</button>}
      </div>
      {(message || errors?.length > 0) && (
        <div className="wf-notes">
          {message && <p className="ai-note">{message}</p>}
          {errors?.length > 0 && <ul className="wf-errors">{errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        </div>
      )}

      <div className="wf-work">
        <WorkflowCanvas
          steps={definition.steps || []}
          selected={selected}
          status={run?.status}
          onSelect={setSelected}
          onInsert={insertStep}
          onRemove={removeStep}
          onMove={moveStep}
        />
      </div>
      <div className={`wf-bottom${bottomH ? ' sized' : ''}`} ref={bottomRef} style={bottomH ? { height: bottomH } : undefined}>
        <div className="wf-bottom-grip" role="separator" aria-orientation="horizontal" aria-label="Resize the bottom bar"
          title="Drag to resize, double click for the default size" onPointerDown={dragBottom} onDoubleClick={resetBottom} />
        {selected !== null && definition.steps[selected] && (
          <WorkflowStepEditor step={definition.steps[selected]} index={selected} onChange={(step) => editStep(selected, step)}
            providers={loadedProviders} steps={definition.steps} />
        )}
        {selected === null && (
          <div className="wf-editor">
            <span className="wf-editor-title">Workflow</span>
            <p className="wf-hint">Click a step to edit it, + between steps to insert one, drag a step to move it. Steps run left to right.</p>
            <Field label="Max answer tokens"><Num value={definition.agent?.max_tokens ?? 800} min={100} max={8000} step={100} onChange={(v) => edit({ ...definition, agent: { ...definition.agent, max_tokens: v } })} /></Field>
            <p className="wf-hint">Agent: {definition.agent?.provider || 'fake'}{definition.agent?.model ? ` · ${definition.agent.model}` : ''}. Keys are managed in the AI providers sidebar.</p>
          </div>
        )}
        {run && <RunPanel run={run} running={running} />}
      </div>
    </div>
  )
}

// Live log and verdict of the current run
function RunPanel({ run, running }) {
  return (
    <section className="wf-run">
      <div className="ai-heading-row">
        <h2 className="ai-heading">Run {running ? <span className="ai-status wait">running</span> : run.verdict ? <span className={`ai-status ${run.verdict.correct ? 'ok' : 'bad'}`}>{run.verdict.correct ? 'correct' : 'wrong'}</span> : <span className="ai-status warn">ended</span>}</h2>
      </div>
      {run.verdict && (
        <p className="wf-verdict">
          Injected <code>{run.verdict.truth}</code>, the agent said <code>{run.verdict.said || 'nothing'}</code>
          {run.verdict.detection_latency_s != null && <> · trigger {run.verdict.detection_latency_s} s after the fault started</>}
          {run.saved?.cloud && <> · saved to {run.saved.cloud}</>}
        </p>
      )}
      {run.verdict?.agents?.length > 1 && <AgentVerdicts verdict={run.verdict} />}
      <ol className="wf-log">
        {run.events.map((e, i) => <li key={i} className={e.bad ? 'bad' : ''}><span className="wf-log-t">{e.t != null ? `${e.t.toFixed(0)} s` : ''}</span>{e.text}</li>)}
      </ol>
    </section>
  )
}

// Each agent's diagnosis when the agent step asked several
function AgentVerdicts({ verdict }) {
  return (
    <table className="wf-agent-table">
      <caption>{verdict.correct_agents} of {verdict.agents.length} agents named <code>{verdict.truth}</code></caption>
      <thead><tr><th>Agent</th><th>Said</th><th>Result</th><th>Tools</th><th>Time</th></tr></thead>
      <tbody>
        {verdict.agents.map((a) => (
          <tr key={a.agent}>
            <td>{a.agent}{a.agent === verdict.agent ? ' (acts)' : ''}</td>
            <td>{a.error ? '—' : <code>{a.said || 'nothing'}</code>}</td>
            <td className={a.error ? 'warn' : a.correct ? 'ok' : 'bad'}>{a.error ? `error: ${a.error}` : a.correct ? 'correct' : 'wrong'}</td>
            <td>{a.calls ? `${a.calls} call${a.calls === 1 ? '' : 's'}` : '—'}</td>
            <td>{a.seconds} s{a.waited_s > 0 ? ` (+${a.waited_s} s waiting${a.tries > 1 ? `, ${a.tries} tries` : ''})` : ''}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// Results tab of the AI view: every finished workflow run, newest first (outputs/workflows of the project)
export function PastRuns() {
  const [runs, setRuns] = useState(null)
  const refreshRuns = useCallback(() => listRuns().then((data) => setRuns(data.runs || [])).catch(() => setRuns([])), [])
  useEffect(() => { refreshRuns() }, [refreshRuns])
  return (
    <section className="ai-section">
      <div className="ai-heading-row">
        <h2 className="ai-heading">Past runs</h2>
        <button type="button" className="ai-btn" onClick={refreshRuns}>Refresh</button>
      </div>
      {runs?.length === 0 && <p className="ai-check-detail">No runs yet.</p>}
      {runs?.map((row) => (
        <div key={row.id} className="wf-run-row">
          <span className="wf-item-name">{row.workflow} <span className={`ai-status ${row.ok ? (row.verdict?.correct ? 'ok' : 'bad') : 'warn'}`}>{!row.ok ? 'failed' : row.verdict ? (row.verdict.correct ? 'correct' : 'wrong') : 'no verdict'}</span></span>
          <span className="ai-check-detail">
            {formatWhen(row.started_at)} · {row.agent?.provider}{row.agent?.model ? ` ${row.agent.model}` : ''}
            {row.verdict && ` · injected ${row.verdict.truth}, said ${row.verdict.said || 'nothing'}`}
            {row.verdict?.agents?.length > 1 && ` · ${row.verdict.correct_agents} of ${row.verdict.agents.length} agents correct`}
            {row.trigger?.latency_s != null && ` · trigger ${row.trigger.latency_s} s after the fault`}
            {!row.ok && row.error && ` · ${row.error}`}
          </span>
        </div>
      ))}
      {runs === null && <p className="ai-check-detail">Loading…</p>}
    </section>
  )
}
