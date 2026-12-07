import { useMemo, useState } from 'react'
import { postJson } from '../orionSession.js'

const DEFAULT_PROMPT = 'You will work on {device}. Keep the fiber diameter at {target_mm} ± {tol_mm} mm for {duration} minutes without breaking the fiber.'

export const ARMS = [
  { id: 'A', label: 'FrED only', detail: 'telemetry and the built-in diameter camera' },
  { id: 'B', label: '+ external camera', detail: 'images of the machine on request' },
  { id: 'C', label: '+ digital twin', detail: 'predict and estimate with the twin' },
  { id: 'D', label: '+ camera + twin', detail: 'everything' },
]

const FAULTS = [
  { id: 'none', effect: 'No fault: baseline run' },
  { id: 'heater_degraded', effect: 'heater power ×0.6' },
  { id: 'thermistor_drift', effect: 'temperature reads +8 °C' },
  { id: 'feed_slip', effect: 'extruder feed ×0.7' },
  { id: 'bearing_wear', effect: 'spooler power ×0.65' },
  { id: 'encoder_missed', effect: 'spooler encoder counts ×0.8' },
  { id: 'fan_degraded', effect: 'fan duty ×0.3' },
  { id: 'camera_bias', effect: 'camera diameter +0.05 mm' },
  { id: 'camera_dropout', effect: '60 % of camera frames rejected' },
]

const EFFORTS = ['low', 'medium', 'high', 'max']

const newSeed = () => Math.floor(Math.random() * 1e6)

function Field({ label, hint, children, wide }) {
  return (
    <label className={`xp-field${wide ? ' wide' : ''}`}>
      <span className="xp-label">{label}</span>
      {children}
      {hint && <span className="xp-hint">{hint}</span>}
    </label>
  )
}

function NumberInput({ value, onChange, min, max, step = 1, unit }) {
  return (
    <span className="xp-number">
      <input
        className="ai-input"
        type="number"
        value={value}
        min={min}
        max={max}
        step={step}
        onChange={(event) => onChange(event.target.value === '' ? '' : Number(event.target.value))}
      />
      {unit && <span className="xp-unit">{unit}</span>}
    </span>
  )
}

function Section({ index, title, children }) {
  return (
    <fieldset className="xp-section">
      <legend className="xp-legend"><span>{index}</span>{title}</legend>
      {children}
    </fieldset>
  )
}

function formatHours(minutes) {
  if (!Number.isFinite(minutes)) return '—'
  if (minutes < 60) return `${Math.round(minutes)} min`
  return `${(minutes / 60).toFixed(1)} h`
}

export default function NewExperimentForm({ providers, onCreated, onCancel }) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [prompt, setPrompt] = useState(DEFAULT_PROMPT)
  const [targetMm, setTargetMm] = useState(0.4)
  const [tolMm, setTolMm] = useState(0.02)

  const [models, setModels] = useState([])
  const [pickProvider, setPickProvider] = useState('')
  const [pickModel, setPickModel] = useState('')
  const [effort, setEffort] = useState('high')
  const [maxTokensM, setMaxTokensM] = useState(2)
  const [maxCostUsd, setMaxCostUsd] = useState(5)

  const [arms, setArms] = useState(['A'])

  const [durationMin, setDurationMin] = useState(15)
  const [wakeS, setWakeS] = useState(15)
  const [silentS, setSilentS] = useState(60)
  const [onBreak, setOnBreak] = useState('end')

  const [faults, setFaults] = useState([])
  const [faultAtMin, setFaultAtMin] = useState(5)
  const [faultS, setFaultS] = useState(120)
  const [faultJitterMin, setFaultJitterMin] = useState(1)

  const [reps, setReps] = useState(5)
  const [plant, setPlant] = useState('sim')
  const [devices, setDevices] = useState([])
  const [deviceDraft, setDeviceDraft] = useState('')
  const [seed, setSeed] = useState(newSeed)

  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  const providerList = providers || []
  const chosenProvider = providerList.find((item) => item.id === pickProvider)
  const placeholders = useMemo(() => [...new Set((prompt.match(/\{[a-z_]+\}/g) || []))], [prompt])

  const addModel = () => {
    const model = pickModel.trim()
    if (!pickProvider || !model) return
    if (models.some((item) => item.provider === pickProvider && item.model === model)) return
    setModels((rows) => [...rows, { provider: pickProvider, model }])
    setPickModel('')
  }

  const addDevice = () => {
    const id = deviceDraft.trim()
    if (!id || devices.includes(id)) return
    setDevices((rows) => [...rows, id])
    setDeviceDraft('')
  }

  const toggleArm = (id) => setArms((rows) => (rows.includes(id) ? rows.filter((item) => item !== id) : [...rows, id].sort()))

  const toggleFault = (id) => setFaults((rows) => (rows.includes(id) ? rows.filter((item) => item !== id) : FAULTS.map((f) => f.id).filter((f) => f === id || rows.includes(f))))
  const injected = faults.some((id) => id !== 'none')

  const conditions = models.length * arms.length * faults.length
  const runs = conditions * (Number(reps) || 0)
  const machineMin = runs * (Number(durationMin) || 0)
  const slots = Math.max(1, devices.length)
  const wallMin = Math.ceil(runs / slots) * (Number(durationMin) || 0)
  const unbalanced = devices.length > 1 && (Number(reps) || 0) % devices.length !== 0

  const problems = [
    !name.trim() && 'a name',
    !prompt.includes('{device}') && 'the {device} placeholder in the prompt',
    models.length === 0 && 'at least one model',
    arms.length === 0 && 'at least one condition',
    !(Number(durationMin) > 0) && 'a duration',
    !(Number(reps) >= 1) && 'repetitions',
    devices.length === 0 && 'at least one device',
    faults.length === 0 && 'an injected fault (or No fault)',
    injected && Number(faultAtMin) + Number(faultJitterMin) >= Number(durationMin) && 'a fault onset inside the run duration',
  ].filter(Boolean)

  const create = async (event) => {
    event.preventDefault()
    if (problems.length) return
    setBusy(true)
    setMessage('')
    const definition = {
      task: { prompt, variables: { target_mm: Number(targetMm), tol_mm: Number(tolMm) } },
      agents: { models, effort, max_tokens_per_run: Math.round(Number(maxTokensM) * 1e6), max_cost_usd_per_run: Number(maxCostUsd) },
      arms,
      faults: { scenarios: faults, at_min: Number(faultAtMin), jitter_min: Number(faultJitterMin), duration_s: Number(faultS), told_to_agent: false },
      protocol: {
        duration_min: Number(durationMin),
        wake_interval_s: Number(wakeS),
        abort_if_silent_s: Number(silentS),
        on_fiber_break: onBreak,
      },
      execution: { repetitions: Number(reps), plant, devices, order: 'randomized_balanced_by_device', seed: Number(seed) },
      totals: { conditions, runs, machine_min: machineMin, wall_min: wallMin },
    }
    const data = await postJson('/api/ai/experiments', { name, description, definition })
    setBusy(false)
    if (!data.ok) { setMessage(data.error || 'Could not create it.'); return }
    onCreated(data.experiment)
  }

  return (
    <form className="xp-form" onSubmit={create}>
      <Section index="1" title="Definition">
        <Field label="Name" wide>
          <input className="ai-input" value={name} placeholder="Diameter 0.40 with camera dropout" autoFocus onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label="What it tests" wide>
          <textarea className="ai-input ai-textarea" rows={2} value={description} placeholder="Optional" onChange={(event) => setDescription(event.target.value)} />
        </Field>
        <Field
          label="Task prompt"
          wide
          hint={`The same text for every model. Filled per run: ${placeholders.join(' ') || 'no placeholders'}${prompt.includes('{device}') ? '' : ' · {device} is required'}`}
        >
          <textarea className="ai-input ai-textarea xp-prompt" rows={4} value={prompt} onChange={(event) => setPrompt(event.target.value)} />
        </Field>
        <div className="xp-row">
          <Field label="Target diameter {target_mm}"><NumberInput value={targetMm} onChange={setTargetMm} min={0.05} max={2} step={0.01} unit="mm" /></Field>
          <Field label="Tolerance {tol_mm}"><NumberInput value={tolMm} onChange={setTolMm} min={0.005} max={0.5} step={0.005} unit="± mm" /></Field>
        </div>
      </Section>

      <Section index="2" title="Agents">
        <div className="xp-row xp-pick">
          <Field label="Provider">
            <select className="ai-input" value={pickProvider} onChange={(event) => { setPickProvider(event.target.value); setPickModel('') }}>
              <option value="">Choose…</option>
              {providerList.map((item) => (
                <option key={item.id} value={item.id}>{item.label}{item.loaded ? '' : ' (no key yet)'}</option>
              ))}
            </select>
          </Field>
          <Field label="Model" hint={chosenProvider && !chosenProvider.model_ids?.length ? 'Type the model id. Test the key to get the list.' : undefined}>
            <input
              className="ai-input"
              list="xp-model-ids"
              value={pickModel}
              placeholder="model id"
              disabled={!pickProvider}
              onChange={(event) => setPickModel(event.target.value)}
              onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addModel() } }}
            />
            <datalist id="xp-model-ids">
              {(chosenProvider?.model_ids || []).map((id) => <option key={id} value={id} />)}
            </datalist>
          </Field>
          <button type="button" className="ai-btn xp-add" disabled={!pickProvider || !pickModel.trim()} onClick={addModel}>Add</button>
        </div>
        {models.length > 0 && (
          <div className="xp-chips">
            {models.map((item) => (
              <span key={`${item.provider}/${item.model}`} className="xp-chip">
                <span className="ai-muted">{providerList.find((p) => p.id === item.provider)?.label || item.provider}</span> {item.model}
                <button type="button" aria-label={`Remove ${item.model}`} onClick={() => setModels((rows) => rows.filter((row) => row !== item))}>×</button>
              </span>
            ))}
          </div>
        )}
        <div className="xp-row">
          <Field label="Reasoning effort" hint="Mapped to each provider's own setting">
            <select className="ai-input" value={effort} onChange={(event) => setEffort(event.target.value)}>
              {EFFORTS.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </Field>
          <Field label="Token cap per run"><NumberInput value={maxTokensM} onChange={setMaxTokensM} min={0.1} step={0.1} unit="M tokens" /></Field>
          <Field label="Cost cap per run"><NumberInput value={maxCostUsd} onChange={setMaxCostUsd} min={0.1} step={0.5} unit="USD" /></Field>
        </div>
      </Section>

      <Section index="3" title="Conditions">
        <p className="xp-hint xp-lead">What the agent can see through the MCP. Every model runs every condition.</p>
        <div className="xp-arms">
          {ARMS.map((arm) => (
            <label key={arm.id} className={`xp-arm${arms.includes(arm.id) ? ' on' : ''}`}>
              <input type="checkbox" checked={arms.includes(arm.id)} onChange={() => toggleArm(arm.id)} />
              <span className="xp-arm-id">{arm.id}</span>
              <span className="xp-arm-text"><span>{arm.label}</span><span className="xp-hint">{arm.detail}</span></span>
            </label>
          ))}
        </div>
      </Section>

      <Section index="4" title="Injected fault">
        <p className="xp-hint xp-lead">The fault the agent works against. Each one you pick is its own condition. The agent is not told which fault it is.</p>
        <div className="xp-arms">
          {FAULTS.map((fault) => (
            <label key={fault.id} className={`xp-arm${faults.includes(fault.id) ? ' on' : ''}`}>
              <input type="checkbox" checked={faults.includes(fault.id)} onChange={() => toggleFault(fault.id)} />
              <span className="xp-arm-text"><span className="xp-mono">{fault.id}</span><span className="xp-hint">{fault.effect}</span></span>
            </label>
          ))}
        </div>
        {injected && (
          <div className="xp-row">
            <Field label="Starts at"><NumberInput value={faultAtMin} onChange={setFaultAtMin} min={0} step={0.5} unit="min" /></Field>
            <Field label="Random shift" hint="± around the start, so it is not predictable"><NumberInput value={faultJitterMin} onChange={setFaultJitterMin} min={0} step={0.5} unit="± min" /></Field>
            <Field label="Lasts" hint="5 to 300 s; the machine clears it after"><NumberInput value={faultS} onChange={setFaultS} min={5} max={300} step={5} unit="s" /></Field>
          </div>
        )}
      </Section>

      <Section index="5" title="Run protocol">
        <div className="xp-row">
          <Field label="Duration {duration}"><NumberInput value={durationMin} onChange={setDurationMin} min={1} max={180} unit="min" /></Field>
          <Field label="Agent wakes every"><NumberInput value={wakeS} onChange={setWakeS} min={2} max={300} unit="s" /></Field>
          <Field label="Abort if the agent is silent"><NumberInput value={silentS} onChange={setSilentS} min={10} max={600} unit="s" /></Field>
        </div>
        <Field label="If the fiber breaks" wide>
          <select className="ai-input" value={onBreak} onChange={(event) => setOnBreak(event.target.value)}>
            <option value="end">End the run (counts as a break)</option>
            <option value="rethread">Operator rethreads, the run continues</option>
          </select>
        </Field>
      </Section>

      <Section index="6" title="Execution">
        <div className="xp-row">
          <Field label="Repetitions per condition" hint="5 or more for confidence intervals"><NumberInput value={reps} onChange={setReps} min={1} max={100} /></Field>
          <Field label="Plant">
            <select className="ai-input" value={plant} onChange={(event) => setPlant(event.target.value)}>
              <option value="sim">Simulated (perturbed twin)</option>
              <option value="real">Real FrED</option>
            </select>
          </Field>
          <Field label="Random seed">
            <span className="xp-number">
              <input className="ai-input" type="number" value={seed} onChange={(event) => setSeed(event.target.value)} />
              <button type="button" className="ai-btn" onClick={() => setSeed(newSeed())}>New</button>
            </span>
          </Field>
        </div>
        <Field label="Device pool" wide hint="One run at a time per device; each run gets its device in {device}. Order is randomized and balanced so every model and condition runs equally on every device.">
          <span className="xp-number">
            <input
              className="ai-input"
              value={deviceDraft}
              placeholder={plant === 'sim' ? 'fred3-sim-1' : 'fred3-lab-1'}
              onChange={(event) => setDeviceDraft(event.target.value)}
              onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addDevice() } }}
            />
            <button type="button" className="ai-btn" disabled={!deviceDraft.trim()} onClick={addDevice}>Add</button>
          </span>
        </Field>
        {devices.length > 0 && (
          <div className="xp-chips">
            {devices.map((id) => (
              <span key={id} className="xp-chip">{id}<button type="button" aria-label={`Remove ${id}`} onClick={() => setDevices((rows) => rows.filter((row) => row !== id))}>×</button></span>
            ))}
          </div>
        )}
        {plant === 'real' && <p className="xp-hint">Real FrED: an operator starts the loops on each machine before every run.</p>}
      </Section>

      <div className="xp-summary">
        <div><span className="xp-big">{runs}</span><span className="xp-hint">runs</span></div>
        <div><span className="xp-big">{conditions}</span><span className="xp-hint">{models.length} model{models.length === 1 ? '' : 's'} × {arms.length} arm{arms.length === 1 ? '' : 's'} × {faults.length} fault{faults.length === 1 ? '' : 's'}</span></div>
        <div><span className="xp-big">{formatHours(machineMin)}</span><span className="xp-hint">machine time</span></div>
        <div><span className="xp-big">{formatHours(wallMin)}</span><span className="xp-hint">with {slots} device{slots === 1 ? '' : 's'} in parallel</span></div>
      </div>
      {unbalanced && <p className="xp-hint xp-warn">Repetitions ({reps}) are not a multiple of the devices ({devices.length}): the balance across devices will not be exact.</p>}
      {problems.length > 0 && <p className="xp-hint">Missing: {problems.join(', ')}.</p>}

      <div className="ai-row-actions">
        <button type="button" className="ai-btn" onClick={onCancel}>Cancel</button>
        <button type="submit" className="ai-btn primary" disabled={busy || problems.length > 0}>{busy ? 'Creating…' : 'Create experiment'}</button>
      </div>
      {message && <span className="ai-check-detail ai-error">{message}</span>}
    </form>
  )
}
