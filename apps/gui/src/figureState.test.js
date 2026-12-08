import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CALM, figureState } from './figureState.js'

// 30 s of a machine at 10 rows/s; `change` rewrites a column as a function of the row
const run = (change = {}) => {
  const base = {
    device_started: () => 1, target_temperature_C: () => 100, temperature_filtered_C: (i) => 100 + (i % 2), heater_duty_pct: () => 20,
    heater_duty_pct_twin: () => 21, dc_motor_close_loop_enabled: () => 1, spooler_setpoint_rpm: () => 30, spooler_rpm: () => 30,
    spooler_duty_pct: () => 40, spooler_duty_pct_twin: () => 41, extrusion_motor_rpm: () => 0.5, ig_mm_mean_window: () => 0.4,
  }
  const t = Array.from({ length: 300 }, (_, i) => i / 10)
  const series = {}
  for (const [name, value] of Object.entries({ ...base, ...change })) series[name] = t.map((_, i) => value(i))
  return { t, series }
}

test('a steady run is smooth in every region', () => {
  const state = figureState(run(), 299)
  assert.equal(state.status, 'Stable')
  for (const part of [state.thermal, state.winding, state.diameter]) assert.ok(part.level < CALM)
})

test('each disturbance wrinkles its own region only', () => {
  const hot = figureState(run({ temperature_filtered_C: () => 118 }), 299)
  assert.ok(hot.thermal.level > 0.8)
  assert.ok(hot.winding.level < CALM && hot.diameter.level < CALM)
  const slow = figureState(run({ spooler_rpm: () => 20 }), 299)
  assert.ok(slow.winding.level > 0.8 && slow.thermal.level < CALM)
  const rough = figureState(run({ ig_mm_mean_window: (i) => (i % 2 ? 0.2 : 0.6) }), 299)
  assert.ok(rough.diameter.level > 0.5 && rough.winding.level < CALM)
})

test('extra heater effort shows even when the temperature looks normal', () => {
  const state = figureState(run({ heater_duty_pct: () => 45 }), 299)
  assert.equal(state.status, 'Disturbed')
  assert.match(state.thermal.note, /effort/)
})

test('warming up is not a disturbance, and an idle or empty run is calm', () => {
  const warming = figureState(run({ temperature_filtered_C: (i) => 30 + i / 10, spooler_rpm: () => 0, dc_motor_close_loop_enabled: () => 0, extrusion_motor_rpm: () => 0 }), 299)
  assert.equal(warming.status, 'Heating up')
  assert.ok(warming.thermal.level <= 0.3)
  const idle = figureState(run({ device_started: () => 0, dc_motor_close_loop_enabled: () => 0, spooler_rpm: () => 0, extrusion_motor_rpm: () => 0 }), 299)
  assert.equal(idle.status, 'At rest')
  assert.equal(figureState(null, 0).status, 'Waiting for data')
})

test('a diameter off its target wrinkles that region, with or without a healthy copy', () => {
  const off = { ig_mm_mean_window: () => NaN, diameter_mm: () => 0.25, diameter_mm_healthy: () => 0.25, target_diameter_mm: () => 0.8 }
  const state = figureState(run(off), 299)
  assert.equal(state.status, 'Disturbed')
  assert.ok(state.diameter.level > 0.9)
  assert.match(state.diameter.note, /under the 0\.80 mm target/)
  assert.ok(figureState(run({ ...off, target_diameter_mm: () => 0.27 }), 299).diameter.level < CALM)
})
