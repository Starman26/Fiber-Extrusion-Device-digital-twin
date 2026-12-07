import { ACT_MODES, COLUMNS, INFO_BLOCKS, LOOPS, PHASES, SETPOINTS, STEP_TYPES } from '../workflows.js'
import { useFaults } from '../faults.js'

// Fields of the selected step. Each change replaces the whole step through onChange(step).
export default function WorkflowStepEditor({ step, index, onChange }) {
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
      {step.type === 'agent' && <AgentFields step={step} set={set} />}
      {step.type === 'act' && <ActFields step={step} set={set} />}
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

function ConnectFields({ step, set }) {
  const permit = step.permit || {}
  return (
    <>
      <div className="wf-row">
        <Field label="Host" hint="IP of the FrED's Raspberry Pi, 127.0.0.1 for the fake one"><input className="ai-input" value={step.host || ''} spellCheck={false} onChange={(e) => set({ host: e.target.value })} /></Field>
        <Field label="Port"><Num value={step.port ?? 5555} min={1} max={65535} onChange={(v) => set({ port: v })} /></Field>
      </div>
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

function AgentFields({ step, set }) {
  const info = step.info || []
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
    </>
  )
}

function ActFields({ step, set }) {
  const allowed = step.allowed || []
  return (
    <>
      <Field label="Mode"><Select value={step.mode || 'propose'} onChange={(v) => set({ mode: v })} options={[['propose', 'record the proposal only'], ['apply', 'apply the allowed setpoints'], ['none', 'ignore the action']]} /></Field>
      <span className="wf-label">Setpoints the agent may change</span>
      <div className="wf-list">
        {SETPOINTS.map((key) => <Check key={key} label={key} value={allowed.includes(key)} onChange={(v) => set({ allowed: v ? SETPOINTS.filter((x) => x === key || allowed.includes(x)) : allowed.filter((x) => x !== key) })} />)}
      </div>
      {ACT_MODES.includes(step.mode) && step.mode === 'apply' && <p className="wf-hint">Only numbers for the setpoints ticked above are sent; anything else the agent writes is recorded, not applied.</p>}
    </>
  )
}
