import { ACT_MODES, COLUMNS, INFO_BLOCKS, LOOPS, PHASES, SETPOINTS, STEP_TYPES } from '../workflows.js'
import { useEffect, useState } from 'react'
import { useAgentSkeletons } from '../agents.js'
import { useFaults } from '../faults.js'

// Fields of the selected step. Each change replaces the whole step through onChange(step).
export default function WorkflowStepEditor({ step, index, onChange, providers = [], steps = [] }) {
  const meta = STEP_TYPES[step.type]
  const set = (patch) => onChange({ ...step, ...patch })
  return (
    <div className="wf-editor">
      <div className="wf-editor-head">
        <span className="wf-node-index">{index + 1}</span>
        <span className="wf-editor-title">{meta?.label || step.type}</span>
      </div>
      <p className="wf-hint">{meta?.hint}</p>
      {step.type === 'connect' && <ConnectFields step={step} set={set} />}
      {step.type === 'set' && <SetFields step={step} set={set} />}
      {step.type === 'loops' && <LoopsFields step={step} set={set} />}
      {step.type === 'wait' && <WaitFields step={step} set={set} onChange={onChange} />}
      {step.type === 'phase' && <PhaseFields step={step} set={set} />}
      {step.type === 'inject' && <InjectFields step={step} set={set} />}
      {step.type === 'trigger' && <TriggerFields step={step} set={set} onChange={onChange} />}
      {step.type === 'agent' && <AgentFields step={step} set={set} providers={providers} />}
      {step.type === 'act' && <ActFields step={step} set={set} agentStep={steps.find((s) => s.type === 'agent')} />}
      {step.type === 'evaluate' && <p className="wf-hint">Nothing to configure: correct means the fault the agent named is the injected one.</p>}
      {step.type === 'disconnect' && <Check label="Stop the machine's loops at the end (also after an error)" value={step.stop_machine !== false} onChange={(v) => set({ stop_machine: v })} />}
    </div>
  )
}

export function Field({ label, hint, children }) {
  return (
    <label className="wf-field">
      <span className="wf-label">{label}{hint && <span className="wf-hint"> · {hint}</span>}</span>
      {children}
    </label>
  )
}

export function Num({ value, onChange, min, max, step = 1, unit, placeholder }) {
  return (
    <span className="wf-num">
      <input className="ai-input" type="number" value={value ?? ''} min={min} max={max} step={step} placeholder={placeholder}
        onChange={(e) => onChange(e.target.value === '' ? undefined : Number(e.target.value))} />
      {unit && <span className="wf-unit">{unit}</span>}
    </span>
  )
}

export function Check({ label, value, onChange }) {
  return (
    <label className="wf-check">
      <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  )
}

export function Select({ value, onChange, options, placeholder }) {
  return (
    <select className="ai-input wf-select" value={value ?? ''} onChange={(e) => onChange(e.target.value)}>
      {placeholder && <option value="">{placeholder}</option>}
      {options.map((opt) => (Array.isArray(opt) ? <option key={opt[0]} value={opt[0]}>{opt[1]}</option> : <option key={opt} value={opt}>{opt}</option>))}
    </select>
  )
}

function ColumnInput({ value, onChange }) {
  return (
    <>
      <input className="ai-input" list="wf-columns" value={value || ''} spellCheck={false} onChange={(e) => onChange(e.target.value)} placeholder="column of the session" />
      <datalist id="wf-columns">{COLUMNS.map((c) => <option key={c} value={c} />)}</datalist>
    </>
  )
}

const without = (obj, key) => { const next = { ...obj }; delete next[key]; return next }

// The fred3 devices of the ORION account, for connect over MCP
function useOrionDevices(on) {
  const [state, setState] = useState({ list: null, error: '' })
  useEffect(() => {
    if (!on) return undefined
    let live = true
    fetch('/api/orion/devices').then((r) => r.json()).then((body) => {
      if (!live) return
      if (body.ok) setState({ list: body.devices, error: '' })
      else setState({ list: null, error: /orion login|session/i.test(body.error || '') ? 'Not signed in to ORION: use Sign in for MCP.' : body.error })
    }).catch((e) => { if (live) setState({ list: null, error: e.message || String(e) }) })
    return () => { live = false }
  }, [on])
  return state
}

function ConnectFields({ step, set }) {
  const permit = step.permit || {}
  const overMcp = step.via === 'mcp'
  const devices = useOrionDevices(overMcp)
  const options = (devices.list || []).map((d) => [d.id, `${d.id}${d.connected ? '' : ' (offline)'}`])
  if (step.device && !options.some(([id]) => id === step.device)) options.unshift([step.device, step.device])
  return (
    <>
      <div className="wf-row">
        <Field label="Through">
          <Select value={overMcp ? 'mcp' : 'ip'} options={[['ip', 'IP (same network as the Pi)'], ['mcp', 'MCP (your ORION account)']]}
            onChange={(v) => set({ via: v === 'mcp' ? 'mcp' : undefined })} />
        </Field>
      </div>
      {overMcp ? (
        <div className="wf-row">
          <Field label="Device" hint={devices.error || (devices.list ? 'the FrED to follow and control' : 'loading…')}>
            <Select value={step.device || ''} options={options} placeholder="Pick the FrED" onChange={(v) => set({ device: v || undefined })} />
          </Field>
        </div>
      ) : (
        <div className="wf-row">
          <Field label="Host" hint="IP of the FrED's Raspberry Pi, 127.0.0.1 for the fake one"><input className="ai-input" value={step.host || ''} spellCheck={false} onChange={(e) => set({ host: e.target.value })} /></Field>
          <Field label="Port"><Num value={step.port ?? 5555} min={1} max={65535} onChange={(v) => set({ port: v })} /></Field>
        </div>
      )}
      <Check label="Ask permission to control the machine" value={permit.control !== false} onChange={(v) => set({ permit: { ...permit, control: v } })} />
      <Check label="Ask permission to inject faults" value={permit.faults !== false} onChange={(v) => set({ permit: { ...permit, faults: v } })} />
    </>
  )
}

const UNITS = { target_temperature_C: '°C', extrusion_motor_rpm: 'rpm', motor_setpoint_rpm: 'rpm', fan_duty_pct: '%', target_diameter_mm: 'mm' }
const STEPS = { target_temperature_C: 1, extrusion_motor_rpm: 0.05, motor_setpoint_rpm: 1, fan_duty_pct: 5, target_diameter_mm: 0.01 }

function SetFields({ step, set }) {
  const values = step.values || {}
  return (
    <div className="wf-list">
      {SETPOINTS.map((key) => (
        <div key={key} className="wf-row tight">
          <Check label={key} value={key in values} onChange={(on) => set({ values: on ? { ...values, [key]: values[key] ?? 0 } : without(values, key) })} />
          {key in values && <Num value={values[key]} step={STEPS[key]} unit={UNITS[key]} onChange={(v) => set({ values: { ...values, [key]: v ?? 0 } })} />}
        </div>
      ))}
    </div>
  )
}

function LoopsFields({ step, set }) {
  const on = step.on || []
  return (
    <>
      <div className="wf-list">
        {LOOPS.map((name) => <Check key={name} label={name} value={on.includes(name)} onChange={(v) => set({ on: v ? LOOPS.filter((x) => x === name || on.includes(x)) : on.filter((x) => x !== name) })} />)}
      </div>
      <Field label="Dead man" hint="the machine stops these loops by itself after"><Num value={step.max_s ?? 1800} min={10} max={7200} step={60} unit="s" onChange={(v) => set({ max_s: v })} /></Field>
    </>
  )
}

function WaitFields({ step, set, onChange }) {
  const mode = step.until ? 'until' : step.steady ? 'steady' : 'seconds'
  const pick = (next) => {
    const base = { type: 'wait' }
    if (next === 'seconds') onChange({ ...base, seconds: step.seconds ?? 30 })
    if (next === 'until') onChange({ ...base, until: { column: 'temperature_filtered_C', min: 92 }, max_s: step.max_s ?? 300 })
    if (next === 'steady') onChange({ ...base, steady: { column: 'diameter_mm', band: 0.05, for_s: 10 }, max_s: step.max_s ?? 120 })
  }
  return (
    <>
      <Field label="Wait for"><Select value={mode} onChange={pick} options={[['seconds', 'a fixed time'], ['until', 'a column to pass a threshold'], ['steady', 'a column to stay inside a band']]} /></Field>
      {mode === 'seconds' && <Field label="Seconds"><Num value={step.seconds} min={0} max={7200} unit="s" onChange={(v) => set({ seconds: v ?? 0 })} /></Field>}
      {mode === 'until' && (
        <>
          <Field label="Column"><ColumnInput value={step.until.column} onChange={(v) => set({ until: { ...step.until, column: v } })} /></Field>
          <div className="wf-row">
            <Field label="At least"><Num value={step.until.min} step={0.1} placeholder="none" onChange={(v) => set({ until: v === undefined ? without(step.until, 'min') : { ...step.until, min: v } })} /></Field>
            <Field label="At most"><Num value={step.until.max} step={0.1} placeholder="none" onChange={(v) => set({ until: v === undefined ? without(step.until, 'max') : { ...step.until, max: v } })} /></Field>
          </div>
        </>
      )}
      {mode === 'steady' && (
        <>
          <Field label="Column"><ColumnInput value={step.steady.column} onChange={(v) => set({ steady: { ...step.steady, column: v } })} /></Field>
          <div className="wf-row">
            <Field label="Band" hint="max minus min inside the window"><Num value={step.steady.band} min={0} step={0.01} onChange={(v) => set({ steady: { ...step.steady, band: v ?? 0 } })} /></Field>
            <Field label="For"><Num value={step.steady.for_s ?? 10} min={1} unit="s" onChange={(v) => set({ steady: { ...step.steady, for_s: v ?? 10 } })} /></Field>
          </div>
        </>
      )}
      {mode !== 'seconds' && <Field label="Give up after"><Num value={step.max_s ?? 600} min={1} max={7200} unit="s" onChange={(v) => set({ max_s: v })} /></Field>}
    </>
  )
}

function PhaseFields({ step, set }) {
  return (
    <>
      <Field label="Phase"><Select value={step.phase} onChange={(v) => set({ phase: v })} options={PHASES} /></Field>
      <Field label="Note"><input className="ai-input" value={step.note || ''} onChange={(e) => set({ note: e.target.value })} /></Field>
    </>
  )
}

function InjectFields({ step, set }) {
  const faults = useFaults()
  const chosen = faults.find((f) => f.id === step.fault)
  return (
    <>
      <Field label="Fault" hint="from the fault list (Supabase table or catalog)">
        <Select value={step.fault} onChange={(v) => set({ fault: v })} placeholder="Select" options={faults.map((f) => [f.id, `${f.group} · ${f.label}${f.physical ? '' : ' (twin only)'}`])} />
      </Field>
      <div className="wf-row">
        <Field label="Starts after"><Num value={step.after_s ?? 20} min={1} max={3600} unit="s" onChange={(v) => set({ after_s: v })} /></Field>
        <Field label="Random shift"><Num value={step.jitter_s ?? 0} min={0} max={3600} unit="± s" onChange={(v) => set({ jitter_s: v })} /></Field>
        <Field label="Lasts"><Num value={step.duration_s ?? 120} min={5} max={7200} unit="s" onChange={(v) => set({ duration_s: v })} /></Field>
      </div>
      <Check label="Play it in the twin" value={step.twin !== false} onChange={(v) => set({ twin: v })} />
      <Check label={`Play it on the physical FrED${chosen && !chosen.physical ? ' (this fault exists only in the twin)' : ''}`} value={step.physical !== false} onChange={(v) => set({ physical: v })} />
    </>
  )
}

function TriggerFields({ step, set, onChange }) {
  const anomaly = step.anomaly
  return (
    <>
      <div className="wf-row tight">
        <Check label="Fire some seconds after the fault really starts" value={'after_fault_s' in step} onChange={(on) => onChange(on ? { ...step, after_fault_s: 30 } : without(step, 'after_fault_s'))} />
        {'after_fault_s' in step && <Num value={step.after_fault_s} min={0} max={7200} unit="s" onChange={(v) => set({ after_fault_s: v ?? 0 })} />}
      </div>
      <Check label="Fire when a residual stays above a threshold" value={Boolean(anomaly)} onChange={(on) => onChange(on ? { ...step, anomaly: { column: 'innovation_mm', threshold: 0.05, hold_s: 5 } } : without(step, 'anomaly'))} />
      {anomaly && (
        <div className="wf-indent">
          <Field label="Column"><ColumnInput value={anomaly.column} onChange={(v) => set({ anomaly: { ...anomaly, column: v } })} /></Field>
          <div className="wf-row">
            <Field label="|value| above"><Num value={anomaly.threshold} min={0} step={0.01} onChange={(v) => set({ anomaly: { ...anomaly, threshold: v ?? 0 } })} /></Field>
            <Field label="For"><Num value={anomaly.hold_s ?? 5} min={0} unit="s" onChange={(v) => set({ anomaly: { ...anomaly, hold_s: v ?? 0 } })} /></Field>
          </div>
        </div>
      )}
      <Field label="Fire anyway after" hint="timeout; the agent is asked even without a signal"><Num value={step.timeout_s} min={1} max={7200} unit="s" placeholder="none" onChange={(v) => onChange(v === undefined ? without(step, 'timeout_s') : { ...step, timeout_s: v })} /></Field>
    </>
  )
}

const MAX_AGENTS = 30 // apps/scripts/workflow.py MAX_AGENTS
const PER_PROVIDER = 5 // apps/scripts/workflow.py PER_PROVIDER

// One agent of the step: what it leaves empty comes from the workflow's agent (provider, model) and the step (the rest)
function AgentCard({ agent, n, step, providers, skeletons, onChange, onRemove }) {
  const set = (patch) => {
    const next = { ...agent, ...patch }
    for (const key of Object.keys(next)) if (next[key] === undefined || next[key] === '') delete next[key]
    onChange(next)
  }
  const provider = providers.find((p) => p.id === agent.provider)
  const options = [['', "workflow's agent"], ...providers.map((p) => [p.id, p.label])]
  if (agent.provider && !provider) options.push([agent.provider, `${agent.provider} (no key saved)`])
  const skeleton = skeletons.find((s) => s.id === agent.agent)
  const architectures = [['', 'none: the fields below'], ...skeletons.map((s) => [s.id, `${s.name} (${s.id})`])]
  if (agent.agent && !skeleton) architectures.push([agent.agent, `${agent.agent} (not found)`])
  const ownInfo = Array.isArray(agent.info)
  const info = ownInfo ? agent.info : (step.info || INFO_BLOCKS.map(([id]) => id))
  return (
    <div className="wf-agent">
      <div className="wf-agent-head">
        <span className="wf-agent-n">{n}</span>
        <input className="ai-input wf-agent-label" value={agent.label || ''} placeholder="label (optional)" spellCheck={false} onChange={(e) => set({ label: e.target.value })} />
        <button type="button" className="ai-btn" onClick={onRemove} title="Remove this agent">Remove</button>
      </div>
      <Field label="Architecture" hint="an agent of the Agents tab">
        <Select value={agent.agent || ''} options={architectures} onChange={(v) => set(v ? { agent: v, info: undefined, window_s: undefined, message: undefined } : { agent: undefined })} />
      </Field>
      <div className="wf-row">
        <Field label="Provider"><Select value={agent.provider || ''} options={options} onChange={(v) => set({ provider: v || undefined, model: v && v !== 'fake' ? agent.model : undefined })} /></Field>
        {agent.provider && agent.provider !== 'fake' && (
          <Field label="Model">
            {provider?.model_ids?.length
              ? <Select value={agent.model || ''} placeholder="model" options={provider.model_ids} onChange={(v) => set({ model: v })} />
              : <input className="ai-input" value={agent.model || ''} placeholder="model id" spellCheck={false} onChange={(e) => set({ model: e.target.value })} />}
          </Field>
        )}
      </div>
      {agent.agent && (
        <p className="wf-hint wf-skeleton-note">
          {skeleton ? `Its information, window, message, knowledge and tools come from ${skeleton.name}${skeleton.description ? `: ${skeleton.description}` : ''}` : 'No agent with this id in the Agents tab: the run will refuse it.'}
        </p>
      )}
      {!agent.agent && (
        <>
          <Field label="Window" hint="empty: the step's"><Num value={agent.window_s} placeholder={String(step.window_s ?? 60)} min={5} max={3600} unit="s" onChange={(v) => set({ window_s: v })} /></Field>
          <Check label="Its own information" value={ownInfo} onChange={(v) => set({ info: v ? [...info] : undefined })} />
          {ownInfo && (
            <div className="wf-list wf-indent">
              {INFO_BLOCKS.map(([id, label]) => (
                <Check key={id} label={label} value={info.includes(id)} onChange={(v) => set({ info: v ? INFO_BLOCKS.map(([x]) => x).filter((x) => x === id || info.includes(x)) : info.filter((x) => x !== id) })} />
              ))}
            </div>
          )}
          <Field label="Message" hint="empty: the step's">
            <textarea className="ai-input ai-textarea" rows={2} value={agent.message || ''} placeholder={step.message || ''} onChange={(e) => set({ message: e.target.value })} />
          </Field>
        </>
      )}
    </div>
  )
}

function AgentFields({ step, set, providers }) {
  const skeletons = useAgentSkeletons()?.agents || []
  const info = step.info || []
  const agents = Array.isArray(step.agents) ? step.agents : null
  const setAgents = (list) => set({ agents: list && list.length > 1 ? list : list?.[0] && Object.keys(list[0]).length ? list : undefined })
  const add = () => setAgents([...(agents || [{}]), { provider: 'fake' }])
  return (
    <>
      <Field label="Message" hint="what the trigger tells the agent">
        <textarea className="ai-input ai-textarea" rows={3} value={step.message || ''} onChange={(e) => set({ message: e.target.value })} />
      </Field>
      <span className="wf-label">Information the agent gets</span>
      <div className="wf-list">
        {INFO_BLOCKS.map(([id, label, hint]) => (
          <Check key={id} label={`${label} · ${hint}`} value={info.includes(id)} onChange={(v) => set({ info: v ? INFO_BLOCKS.map(([x]) => x).filter((x) => x === id || info.includes(x)) : info.filter((x) => x !== id) })} />
        ))}
      </div>
      <Field label="Window" hint="seconds of telemetry before the trigger"><Num value={step.window_s ?? 60} min={5} max={3600} unit="s" onChange={(v) => set({ window_s: v })} /></Field>
      <p className="wf-hint">Never in the context: the injected fault, the fault and label columns, the IG columns.</p>
      <div className="wf-agents">
        <div className="wf-agents-head">
          <span className="wf-label">Agents <span className="wf-hint">· asked at once, on the same rows (the trigger's)</span></span>
          <button type="button" className="ai-btn" disabled={(agents?.length || 1) >= MAX_AGENTS} onClick={add}>Add agent</button>
        </div>
        {!agents && <p className="wf-hint">One agent: the workflow's (top bar). Add agents to compare architectures (Agents tab) and models in the same run.</p>}
        {agents && (
          <div className="wf-row">
            <Field label="Calls at once per provider" hint={`the rest wait their turn; a rate-limited call is tried again · ${agents.length} of ${MAX_AGENTS} agents`}>
              <Num value={step.per_provider} placeholder={String(PER_PROVIDER)} min={1} max={MAX_AGENTS} onChange={(v) => set({ per_provider: v === undefined ? undefined : Math.max(1, Math.min(MAX_AGENTS, Math.round(v))) })} />
            </Field>
          </div>
        )}
        {agents && (
          <div className="wf-agent-list">
            {agents.map((agent, n) => (
              <AgentCard key={n} agent={agent || {}} n={n + 1} step={step} providers={providers} skeletons={skeletons}
                onChange={(next) => setAgents(agents.map((a, k) => (k === n ? next : a)))}
                onRemove={() => setAgents(agents.filter((_, k) => k !== n))} />
            ))}
          </div>
        )}
      </div>
    </>
  )
}

function ActFields({ step, set, agentStep }) {
  const allowed = step.allowed || []
  const agents = Array.isArray(agentStep?.agents) ? agentStep.agents : []
  return (
    <>
      {agents.length > 1 && (
        <Field label="Agent that acts" hint="the others' proposals are only recorded">
          <Select value={String(step.agent ?? 1)} options={agents.map((a, n) => [String(n + 1), `${n + 1} · ${a.label || (a.provider ? `${a.provider}${a.model ? ` ${a.model}` : ''}` : "workflow's agent")}`])}
            onChange={(v) => set({ agent: Number(v) === 1 ? undefined : Number(v) })} />
        </Field>
      )}
      <Field label="Mode"><Select value={step.mode || 'propose'} onChange={(v) => set({ mode: v })} options={[['propose', 'record the proposal only'], ['apply', 'apply the allowed setpoints'], ['none', 'ignore the action']]} /></Field>
      <span className="wf-label">Setpoints the agent may change</span>
      <div className="wf-list">
        {SETPOINTS.map((key) => <Check key={key} label={key} value={allowed.includes(key)} onChange={(v) => set({ allowed: v ? SETPOINTS.filter((x) => x === key || allowed.includes(x)) : allowed.filter((x) => x !== key) })} />)}
      </div>
      {ACT_MODES.includes(step.mode) && step.mode === 'apply' && <p className="wf-hint">Only numbers for the setpoints ticked above are sent; anything else the agent writes is recorded, not applied.</p>}
    </>
  )
}
