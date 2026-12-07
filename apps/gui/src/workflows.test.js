import { test } from 'node:test'
import assert from 'node:assert/strict'
import { STEP_ORDER, STEP_TYPES, describeEvent, newWorkflow, stepSummary } from './workflows.js'

test('every step type makes a step of its own type with a summary', () => {
  for (const type of STEP_ORDER) {
    const step = STEP_TYPES[type].make()
    assert.equal(step.type, type)
    assert.equal(typeof stepSummary(step), 'string')
  }
})

test('a new workflow starts with connect and only uses known step types', () => {
  const wf = newWorkflow()
  assert.equal(wf.steps[0].type, 'connect')
  assert.ok(wf.steps.every((step) => STEP_ORDER.includes(step.type)))
  assert.ok(wf.steps.findIndex((s) => s.type === 'trigger') < wf.steps.findIndex((s) => s.type === 'agent'))
  assert.equal(wf.agent.provider, 'fake')
})

test('summaries describe what the step will do', () => {
  assert.equal(stepSummary({ type: 'wait', seconds: 30 }), '30 s')
  assert.equal(stepSummary({ type: 'wait', until: { column: 'temperature_filtered_C', min: 92 } }), 'until temperature_filtered_C ≥ 92')
  assert.equal(stepSummary({ type: 'trigger', after_fault_s: 30, timeout_s: 300 }), '30 s after fault or timeout 300 s')
  assert.equal(stepSummary({ type: 'nope' }), 'nope')
})

test('progress events become log lines, and bookkeeping events none', () => {
  assert.equal(describeEvent({ step: 1, status: 'start', type: 'set' }), null)
  assert.equal(describeEvent({ step: 8, status: 'fired', reason: 'after_fault', latency_s: 30 }), 'Trigger: after_fault · 30 s after the fault')
  assert.equal(describeEvent({ step: 11, status: 'verdict', correct: true, said: 'feed_slip', truth: 'feed_slip' }), 'Verdict: correct (feed_slip vs feed_slip)')
  assert.equal(describeEvent({ step: -1, status: 'stopped', text: 'stopped by the user' }), 'Stopped by the user; stopping the machine')
  assert.equal(describeEvent({ shadow: { fault_ack: 'feed_slip' } }), 'FrED is playing feed_slip')
  assert.equal(describeEvent({ end: true, ok: false, error: 'boom' }), 'Run ended: boom')
})
