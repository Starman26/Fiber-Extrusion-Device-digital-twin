// Agent workflows: the step types of apps/scripts/workflow.py, their defaults and summaries, and the /api/workflows calls

export const SETPOINTS = ['target_temperature_C', 'extrusion_motor_rpm', 'motor_setpoint_rpm', 'fan_duty_pct', 'target_diameter_mm']
export const LOOPS = ['fans', 'temperature', 'spooler', 'extruder']
export const PHASES = ['waiting', 'extrusion_ok', 'fiber_broke', 'insufficient_material', 'other']
export const INFO_BLOCKS = [
  ['telemetry_window', 'Telemetry window', 'the last seconds of the machine and twin columns, downsampled'],
  ['twin_residuals', 'Twin residuals', 'measurement minus twin, last window versus the one before'],
  ['fault_catalog', 'Fault list', 'the ids and labels the agent may answer with'],
  ['machine_info', 'Machine info', 'which machine, sampling rate'],
  ['inputs', 'Inputs sent', 'the setpoints this workflow sent'],
]
export const ACT_MODES = ['propose', 'apply', 'none']
export const MACHINES = ['fred3', 'mit', 'v3']
export const COLUMNS = ['temperature_filtered_C', 'diameter_mm', 'spooler_rpm', 'heater_duty_pct', 'extruder_rpm_logged',
  'innovation_mm', 'innovation_temperature_C', 'innovation_rpm', 'residual_mm']

const num = (v, digits = 1) => (Number.isFinite(Number(v)) ? Number(Number(v).toFixed(digits)) : v)

export const STEP_TYPES = {
  connect: {
    label: 'Connect', group: 'machine',
    hint: 'Start the shadow twin on the FrED and ask for permission to control it and inject faults.',
    make: () => ({ type: 'connect', host: '127.0.0.1', port: 5555, permit: { control: true, faults: true } }),
    summary: (s) => `${s.via === 'mcp' ? `${s.device || '?'} · MCP` : `${s.host || '?'}:${s.port ?? 5555}`}${s.permit?.faults ? ' · faults' : ''}`,
  },
  set: {
    label: 'Set inputs', group: 'machine',
    hint: 'Setpoints sent to the machine through the twin.',
    make: () => ({ type: 'set', values: { target_temperature_C: 100, motor_setpoint_rpm: 40, fan_duty_pct: 40 } }),
    summary: (s) => Object.entries(s.values || {}).map(([k, v]) => `${k.replace(/_(C|pct|rpm|mm)$/, '')} ${v}`).join(', ') || 'nothing',
  },
  loops: {
    label: 'Start loops', group: 'machine',
    hint: 'Control loops to start, in the machine order: fans, temperature, spooler, extruder.',
    make: () => ({ type: 'loops', on: ['fans', 'temperature', 'spooler'], max_s: 900 }),
    summary: (s) => (s.on || []).join(', ') || 'none',
  },
  wait: {
    label: 'Wait', group: 'flow',
    hint: 'Seconds, a threshold on a column, or a column that stays inside a band.',
    make: () => ({ type: 'wait', seconds: 30 }),
    summary: (s) => {
      if (s.until) return `until ${s.until.column} ${'min' in s.until ? `≥ ${s.until.min}` : ''}${'max' in s.until ? ` ≤ ${s.until.max}` : ''}`
      if (s.steady) return `${s.steady.column} steady ±${s.steady.band} for ${s.steady.for_s ?? 10} s`
      return `${s.seconds ?? 0} s`
    },
  },
  phase: {
    label: 'Mark phase', group: 'flow',
    hint: 'Marks the process phase in both recordings.',
    make: () => ({ type: 'phase', phase: 'extrusion_ok', note: 'workflow' }),
    summary: (s) => s.phase || '?',
  },
  inject: {
    label: 'Inject fault', group: 'fault',
    hint: 'Queues a fault; it starts after a delay (± jitter) and ends by itself. The agent is never told.',
    make: () => ({ type: 'inject', fault: 'feed_slip', after_s: 20, jitter_s: 10, duration_s: 90, twin: true, physical: true }),
    summary: (s) => `${s.fault || '?'} · after ${s.after_s ?? 20}±${s.jitter_s ?? 0} s · ${s.duration_s ?? 120} s`,
  },
  trigger: {
    label: 'Trigger', group: 'agent',
    hint: 'What wakes the agent: seconds after the fault really starts, a residual above a threshold, or a timeout.',
    make: () => ({ type: 'trigger', after_fault_s: 30, anomaly: { column: 'innovation_mm', threshold: 0.05, hold_s: 5 }, timeout_s: 300 }),
    summary: (s) => [
      'after_fault_s' in s && `${s.after_fault_s} s after fault`,
      s.anomaly && `|${s.anomaly.column}| > ${s.anomaly.threshold}`,
      'timeout_s' in s && `timeout ${s.timeout_s} s`,
    ].filter(Boolean).join(' or '),
  },
  agent: {
    label: 'Ask the agent', group: 'agent',
    hint: 'One message to the model with the information blocks you pick; with several agents, all of them at once on the same rows.',
    make: () => ({ type: 'agent', message: 'Something failed on the FrED in the last minute. Identify which fault it is and propose one corrective action.',
      info: ['telemetry_window', 'twin_residuals', 'fault_catalog', 'machine_info', 'inputs'], window_s: 60 }),
    summary: (s) => `${s.agents?.length > 1 ? `${s.agents.length} agents · ` : ''}${(s.info || []).length} info block${(s.info || []).length === 1 ? '' : 's'} · ${s.window_s ?? 60} s window`,
  },
  act: {
    label: 'Act', group: 'agent',
    hint: 'What happens with the action the agent proposes: only record it, or apply the allowed setpoints.',
    make: () => ({ type: 'act', mode: 'propose', allowed: ['motor_setpoint_rpm', 'extrusion_motor_rpm'] }),
    summary: (s) => `${s.mode || 'propose'}${s.agent > 1 ? ` · agent ${s.agent}` : ''}${(s.allowed || []).length ? ` · ${(s.allowed || []).length} setpoints` : ''}`,
  },
  evaluate: {
    label: 'Evaluate', group: 'agent',
    hint: 'Compares the fault the agent named with the one injected.',
    make: () => ({ type: 'evaluate' }),
    summary: () => 'answer vs injected fault',
  },
  disconnect: {
    label: 'Disconnect', group: 'machine',
    hint: 'Stops what the workflow started on the machine and closes the twin.',
    make: () => ({ type: 'disconnect', stop_machine: true }),
    summary: (s) => (s.stop_machine === false ? 'leave the machine running' : 'stop the machine'),
  },
}

export const STEP_ORDER = Object.keys(STEP_TYPES)

export const stepSummary = (step) => {
  const meta = STEP_TYPES[step?.type]
  if (!meta) return step?.type || '?'
  try { return meta.summary(step) } catch { return '' }
}

export const newWorkflow = () => ({
  name: 'new workflow',
  version: 1,
  machine: 'fred3',
  agent: { provider: 'fake', model: '' },
  steps: [
    STEP_TYPES.connect.make(),
    STEP_TYPES.set.make(),
    STEP_TYPES.loops.make(),
    { type: 'wait', until: { column: 'temperature_filtered_C', min: 92 }, max_s: 300 },
    { type: 'loops', on: ['extruder'], max_s: 900 },
    STEP_TYPES.phase.make(),
    STEP_TYPES.inject.make(),
    STEP_TYPES.trigger.make(),
    STEP_TYPES.agent.make(),
    STEP_TYPES.act.make(),
    STEP_TYPES.evaluate.make(),
    STEP_TYPES.disconnect.make(),
  ],
})

export const cloneWorkflow = (definition) => JSON.parse(JSON.stringify(definition))

const asJson = async (r) => {
  const body = await r.json()
  if (!r.ok && body.ok !== false) throw new Error(`request failed (${r.status})`)
  return body
}
const postJson = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(asJson)

export const listWorkflows = () => fetch('/api/workflows').then(asJson)
export const readWorkflow = (source, file) => fetch(`/api/workflows/one?source=${encodeURIComponent(source)}&file=${encodeURIComponent(file)}`).then(asJson)
export const validateWorkflow = (definition) => postJson('/api/workflows/validate', { definition })
export const saveWorkflow = (definition, file) => postJson('/api/workflows/save', { definition, file })
export const deleteWorkflow = (file) => postJson('/api/workflows/delete', { file })
export const runWorkflow = (source, file) => postJson('/api/workflows/run', { source, file })
export const stopWorkflow = (id) => postJson('/api/workflows/stop', { id })
export const activeWorkflow = () => fetch('/api/workflows/active').then(asJson)
export const listRuns = () => fetch('/api/workflows/runs').then(asJson)
export const workflowEvents = (id) => new EventSource(`/api/workflows/events?id=${encodeURIComponent(id)}`)

// Human line for one progress event of workflow_run.py
export function describeEvent(msg) {
  if (msg.end) return msg.ok ? 'Run finished.' : `Run ended: ${msg.error || 'error'}`
  if (msg.exit !== undefined) return null
  if (msg.fred) return `FrED session ${msg.fred.stamp || ''}`.trim()
  if (msg.shadow) {
    const s = msg.shadow
    if (s.warning) return `Twin: ${s.warning}`
    if (s.refused) return `FrED refused: ${s.refused}`
    if (s.fault_ack !== undefined) return s.fault_ack ? `FrED is playing ${s.fault_ack}` : 'FrED cleared the fault'
    if (s.phase_ack) return `Phase marked: ${s.phase_ack}`
    return null
  }
  const { status } = msg
  if (status === 'start' || status === 'done') return null
  if (status === 'error' || status === 'invalid') return `Error: ${msg.text || (msg.errors || []).join('; ')}`
  if (status === 'stopped') return 'Stopped by the user; stopping the machine'
  if (status === 'warning') return msg.text
  if (status === 'permit') return msg.reply?.refused ? `Permit refused: ${msg.reply.refused}` : 'Permission granted by the FrED'
  if (status === 'set') return `Set ${Object.entries(msg.values || {}).map(([k, v]) => `${k} = ${v}`).join(', ')}`
  if (status === 'loops') return msg.reply?.refused ? `Loops refused: ${msg.reply.refused}` : `Loops on: ${Object.keys(msg.loops || {}).join(', ')}`
  if (status === 'reached') return `${msg.column} reached ${msg.value}`
  if (status === 'not_reached') return `${msg.column} did not reach the threshold in time`
  if (status === 'steady') return `${msg.column} steady (spread ${msg.spread})`
  if (status === 'not_steady') return `${msg.column} never settled`
  if (status === 'phase') return null
  if (status === 'queued') return `Fault ${msg.fault} queued${msg.note ? ` (${msg.note})` : ''}`
  if (status === 'fired') return `Trigger: ${msg.reason}${msg.latency_s != null ? ` · ${msg.latency_s} s after the fault` : ''}`
  if (status === 'answered') return `${msg.agent ? `Agent ${msg.agent}` : 'Agent'} says ${msg.fault ?? '?'}${msg.confidence != null ? ` (confidence ${msg.confidence})` : ''} in ${msg.seconds} s${msg.calls?.length ? ` after ${msg.calls.length} tool call${msg.calls.length === 1 ? '' : 's'} (${[...new Set(msg.calls)].join(', ')})` : ''}`
  if (status === 'agent_error') return `Error from agent ${msg.agent}: ${msg.text}`
  if (status === 'agent_retry') return `Agent ${msg.agent} busy or rate-limited, trying again in ${msg.wait_s} s`
  if (status === 'propose' || status === 'apply' || status === 'none') return `Action ${status}${Object.keys(msg.applied || {}).length ? `: applied ${JSON.stringify(msg.applied)}` : Object.keys(msg.proposed || {}).length ? `: proposed ${JSON.stringify(msg.proposed)}` : ''}`
  if (status === 'verdict') return `Verdict: ${msg.correct ? 'correct' : 'wrong'} (${msg.said || 'nothing'} vs ${msg.truth})${msg.agents?.length > 1 ? ` · ${msg.correct_agents} of ${msg.agents.length} agents correct` : ''}`
  if (status === 'stop_machine') return msg.reply?.refused ? `Machine stop refused: ${msg.reply.refused}` : 'Machine stopped'
  return `${status}`
}

export const _num = num
