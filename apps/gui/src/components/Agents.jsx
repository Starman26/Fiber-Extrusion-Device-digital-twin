import { useCallback, useEffect, useState } from 'react'
import { refreshAgents, useAgentSkeletons } from '../agents.js'
import { INFO_BLOCKS } from '../workflows.js'
import { Check, Field, Num, Select } from './WorkflowStepEditor.jsx'

// Agent skeletons (apps/scripts/agent_skeleton.py): an architecture without its model, run by a workflow with any LLM
const TOOLS = [
  ['physical', 'Machine', "reads the machine's rows up to the trigger"],
  ['dt', 'Digital twin', 'reads the twin next to the machine and its residuals'],
]
const RAG_MODES = [['context', 'in the first message (best chunks for the trigger)'], ['tool', 'a tool: the agent searches it itself']]
const MAX_STEPS = 20 // apps/scripts/agent_skeleton.py MAX_STEPS
const ID = /^[a-z0-9][a-z0-9_-]{0,47}$/

const postJson = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((res) => res.json())

const toolText = (row) => [
  ...TOOLS.filter(([id]) => row.tools?.[id]).map(([, label]) => label.toLowerCase()),
  row.rag && 'knowledge',
].filter(Boolean).join(' · ') || 'no tools'

export default function Agents() {
  const data = useAgentSkeletons()
  const [open, setOpen] = useState(null) // { id, source, agent, isNew }
  const [message, setMessage] = useState('')

  const load = async (row) => {
    const res = await fetch(`/api/agents/one?id=${encodeURIComponent(row.id)}`).then((r) => r.json())
    if (!res.ok) { setMessage(res.error); return }
    setOpen({ id: res.id, source: res.source, agent: res.agent, isNew: false })
  }
  const create = () => setOpen({ id: '', source: 'project', agent: { name: '', info: ['twin_residuals', 'fault_catalog', 'machine_info', 'inputs'], window_s: 60, tools: {} }, isNew: true })

  if (open) return <AgentEditor key={`${open.source}/${open.id}`} start={open} onClose={(note) => { setOpen(null); setMessage(note || '') }} />

  const rows = data?.agents || []
  return (
    <div className="wf-home">
      <div className="ai-heading-row">
        <h2 className="ai-heading">Agents</h2>
        <button type="button" className="ai-btn primary" onClick={create}>New</button>
      </div>
      <p className="ai-check-detail wf-intro">An agent is an architecture: its role, the information it gets, its knowledge files and its tools. A workflow runs each one with the models you pick, so the same architecture is compared across LLMs.</p>
      {message && <p className="ai-note">{message}</p>}
      {!data && <p className="ai-check-detail">Loading…</p>}
      {data && !data.ok && <p className="ai-check-detail ai-error">{data.error}</p>}
      {data && ['project', 'examples'].map((src) => {
        const group = rows.filter((row) => row.source === src)
        if (!group.length && src === 'examples') return null
        return (
          <div key={src} className="wf-group">
            <h3 className="ai-subheading">{src === 'project' ? 'In this project' : 'Examples'}</h3>
            {!group.length && <p className="ai-check-detail">None saved yet. Open an example or press New, then Save.</p>}
            {group.map((row) => (
              <button key={row.id} type="button" className="wf-item" onClick={() => load(row)}>
                <span className="wf-item-name">{row.name} <span className="ai-muted">{row.id}</span>{row.errors?.length > 0 && <span className="ai-status bad">invalid</span>}</span>
                <span className="ai-check-detail">{toolText(row)}{row.description ? ` · ${row.description}` : ''}</span>
                <span className="wf-item-open" aria-hidden="true">›</span>
              </button>
            ))}
          </div>
        )
      })}
    </div>
  )
}

function KnowledgeCheck({ folder }) {
  const [result, setResult] = useState(null)
  const check = useCallback(() => {
    if (!folder) { setResult(null); return }
    postJson('/api/agents/knowledge', { folder }).then(setResult).catch((error) => setResult({ ok: false, error: error.message }))
  }, [folder])
  useEffect(() => { const t = setTimeout(check, 400); return () => clearTimeout(t) }, [check])
  if (!result) return null
  if (!result.ok) return <p className="wf-hint ai-error">{result.error}</p>
  if (!result.exists) return <p className="wf-hint ai-error">No such folder: {result.path}</p>
  return (
    <p className="wf-hint">
      {result.files.length ? `${result.files.length} file${result.files.length === 1 ? '' : 's'}, ${result.chunks} chunks: ${result.files.join(', ')}` : 'Empty: put .md, .txt, .json or .csv files there.'}
      <button type="button" className="ai-btn wf-inline-btn" onClick={check}>Check again</button>
    </p>
  )
}

function AgentEditor({ start, onClose }) {
  const readOnly = start.source === 'examples'
  const [id, setId] = useState(start.isNew ? '' : start.id)
  const [agent, setAgent] = useState(start.agent)
  const [errors, setErrors] = useState(null)
  const [busy, setBusy] = useState('')
  const [dirty, setDirty] = useState(false)

  const set = (patch) => {
    const next = { ...agent, ...patch }
    for (const key of Object.keys(next)) if (next[key] === undefined || next[key] === '') delete next[key]
    setAgent(next)
    setDirty(true)
  }
  const info = Array.isArray(agent.info) ? agent.info : []
  const tools = agent.tools || {}
  const rag = agent.rag || null
  const setTool = (key, on) => {
    const next = { ...tools, [key]: on }
    if (!on) delete next[key]
    set({ tools: next })
  }
  const usesTools = Boolean(tools.physical || tools.dt || rag?.mode === 'tool')
  const copy = readOnly || start.isNew

  const save = async () => {
    const target = copy ? id.trim() : start.id
    if (!ID.test(target)) { setErrors(['id: lowercase letters, digits, _ or -, up to 48 (the file name)']); return }
    setBusy('save')
    const res = await postJson('/api/agents/save', { id: target, agent })
    setBusy('')
    if (!res.ok) { setErrors(res.errors || [res.error]); return }
    await refreshAgents()
    onClose(`Saved ${target}.`)
  }
  const remove = async () => {
    if (!window.confirm(`Delete the agent ${start.id}? Workflows that use it will not validate.`)) return
    setBusy('delete')
    await postJson('/api/agents/delete', { id: start.id })
    await refreshAgents()
    onClose(`Deleted ${start.id}.`)
  }
  const back = () => {
    if (dirty && !window.confirm('Discard the unsaved changes of this agent?')) return
    onClose('')
  }

  return (
    <div className="wf-home wf-agent-editor">
      <div className="ai-heading-row">
        <button type="button" className="wf-back" onClick={back} title="Back to the agents">
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
          Agents
        </button>
        <span className="ai-row-actions">
          {!copy && <button type="button" className="ai-btn" disabled={Boolean(busy)} onClick={remove}>Delete</button>}
          <button type="button" className="ai-btn primary" disabled={Boolean(busy)} onClick={save}>{busy === 'save' ? 'Saving…' : readOnly ? 'Save a copy' : 'Save'}</button>
        </span>
      </div>
      {readOnly && <p className="ai-note">An example: Save a copy keeps it in this project (the same id hides the example).</p>}
      {errors?.length > 0 && <ul className="wf-errors">{errors.map((text) => <li key={text}>{text}</li>)}</ul>}

      <div className="wf-row">
        <Field label="Name"><input className="ai-input" value={agent.name || ''} spellCheck={false} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Id" hint={copy ? 'the file name, used by the workflows' : 'the file name'}>
          {copy
            ? <input className="ai-input" value={id} placeholder={start.id || 'twin_tools'} spellCheck={false} onChange={(e) => setId(e.target.value.toLowerCase())} />
            : <input className="ai-input" value={start.id} disabled />}
        </Field>
      </div>
      <Field label="Description"><input className="ai-input" value={agent.description || ''} onChange={(e) => set({ description: e.target.value })} /></Field>
      <Field label="Role and method" hint="system prompt, before the fixed answer format">
        <textarea className="ai-input ai-textarea" rows={4} value={agent.system || ''} onChange={(e) => set({ system: e.target.value })} />
      </Field>
      <Field label="Message" hint="what the trigger tells it; empty: the agent step's">
        <textarea className="ai-input ai-textarea" rows={2} value={agent.message || ''} onChange={(e) => set({ message: e.target.value })} />
      </Field>

      <span className="wf-label">Information in the first message</span>
      <div className="wf-list">
        {INFO_BLOCKS.map(([key, label, hint]) => (
          <Check key={key} label={`${label} · ${hint}`} value={info.includes(key)} onChange={(v) => set({ info: v ? INFO_BLOCKS.map(([x]) => x).filter((x) => x === key || info.includes(x)) : info.filter((x) => x !== key) })} />
        ))}
      </div>
      <Field label="Window" hint="seconds of telemetry before the trigger; the tools read up to 1200"><Num value={agent.window_s} placeholder="60" min={5} max={3600} unit="s" onChange={(v) => set({ window_s: v })} /></Field>

      <span className="wf-label">Tools <span className="wf-hint">· they read the rows frozen at the trigger, never the fault, label or IG columns</span></span>
      <div className="wf-list">
        {TOOLS.map(([key, label, hint]) => <Check key={key} label={`${label} · ${hint}`} value={tools[key]} onChange={(v) => setTool(key, v)} />)}
        <label className="wf-check disabled" title="no camera frames are recorded with the runs yet">
          <input type="checkbox" checked={false} disabled readOnly />
          <span>Image · not yet: no camera frames are recorded with the runs</span>
        </label>
      </div>

      <Check label="Knowledge files (RAG)" value={Boolean(rag)} onChange={(v) => set({ rag: v ? { folder: 'knowledge/fred', k: 4, mode: 'context' } : undefined })} />
      {rag && (
        <div className="wf-indent">
          <div className="wf-row">
            <Field label="Folder" hint="inside the project"><input className="ai-input" value={rag.folder || ''} spellCheck={false} onChange={(e) => set({ rag: { ...rag, folder: e.target.value } })} /></Field>
            <Field label="Chunks"><Num value={rag.k} placeholder="4" min={1} max={20} onChange={(v) => set({ rag: { ...rag, k: v === undefined ? undefined : Math.round(v) } })} /></Field>
          </div>
          <Field label="How it gets them"><Select value={rag.mode || 'context'} options={RAG_MODES} onChange={(v) => set({ rag: { ...rag, mode: v } })} /></Field>
          <KnowledgeCheck folder={rag.folder} />
        </div>
      )}

      {usesTools && (
        <Field label="Turns with tools" hint={`model calls before it must answer, 1..${MAX_STEPS}`}>
          <Num value={agent.max_steps} placeholder="8" min={1} max={MAX_STEPS} onChange={(v) => set({ max_steps: v === undefined ? undefined : Math.round(v) })} />
        </Field>
      )}
    </div>
  )
}
