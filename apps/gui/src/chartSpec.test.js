// node --test apps/gui/src/chartSpec.test.js
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { buildPanels, inView, isShadowed, specProblem } from './chartSpec.js'

const specs = JSON.parse(readFileSync(new URL('./defaultCharts.json', import.meta.url), 'utf8'))
const spec = specs.twin
const names = (panel, view) => inView(panel.series, view).map((item) => item.name)
const byTitle = (panels) => Object.fromEntries(panels.map((panel) => [panel.title, panel]))

test('the default dashboard is a valid spec with the four FrED charts', () => {
  assert.equal(specProblem(spec), '')
  assert.deepEqual(spec.sections.flatMap((s) => s.charts.map((c) => c.title)),
    ['Temperature', 'Diameter', 'DC Spooling Motor', 'Extrusion and fan'])
})

test('twin alone: the simulated columns are shown in the Twin view', () => {
  const S = {
    temperature_filtered_C: [20, 21], target_temperature_C: [90, 90], heater_duty_pct: [50, 50],
    spooler_rpm: [0, 10], motor_setpoint_rpm: [30, 30], spooler_duty_pct: [10, 20],
    diameter_mm: [0, 0.4], fiber_diameter_mm: [0, 0.41], target_diameter_mm: [0.4, 0.4],
  }
  assert.equal(isShadowed(S), false)
  const p = byTitle(buildPanels(spec, S))
  assert.deepEqual(names(p.Temperature, 'twin'), ['T filtered', 'setpoint', 'heater duty'])
  assert.deepEqual(names(p['DC Spooling Motor'], 'twin'), ['spooler rpm', 'setpoint', 'duty'])
  assert.equal(p['Extrusion and fan'], undefined)
  assert.deepEqual(p.Temperature.replace, { twin: 'heatmap', real: 'heatmap' })
})

test('with a FrED attached: device in Physical Device, twin columns in Twin, both in Compare', () => {
  const S = {
    temperature_filtered_C: [20, 21], temperature_filtered_C_twin: [20, 20.5], target_temperature_C: [90, 90],
    heater_duty_pct: [5, 5], heater_duty_pct_twin: [6, 6],
    diameter_mm: [0.01, 0.4], n_diameter: [1, 2], ig_mm_mean_window: [0, 0], target_diameter_mm: [0.4, 0.4],
    fiber_diameter_mm_twin: [0.3, 0.39], fiber_diameter_mm_sync: [0.3, 0.4],
  }
  assert.equal(isShadowed(S), true)
  const p = byTitle(buildPanels(spec, S))
  assert.deepEqual(names(p.Temperature, 'real'), ['T filtered', 'setpoint', 'heater duty'])
  assert.deepEqual(names(p.Temperature, 'twin'), ['twin', 'setpoint', 'twin duty'])
  assert.deepEqual(names(p.Temperature, 'compare'), ['T filtered', 'twin', 'setpoint'])
  assert.deepEqual(names(p.Diameter, 'compare'), ['camera', 'twin (synced to camera)', 'target'])
  const camera = p.Diameter.series.find((item) => item.name === 'camera')
  assert.deepEqual(camera.values, [null, 0.4])                      // above 0.05 mm
  assert.equal(p.Diameter.series.some((item) => item.name === 'IG-028 (extra)'), false)   // sensor reading nothing
  assert.equal(p.Diameter.hasNear, true)
})

test('points keep fresh samples, and only those near the target when asked', () => {
  const S = { diameter_mm: [0.4, 0.4, 0.6, 0.41], n_diameter: [1, 1, 2, 3], target_diameter_mm: [0.4, 0.4, 0.4, 0.4],
    fiber_diameter_mm_sync: [0, 0, 0, 0] }
  const samples = (onTarget) => byTitle(buildPanels(spec, S, { onTarget })).Diameter.series.find((i) => i.kind === 'points').values
  assert.deepEqual(samples(false), [0.4, null, 0.6, 0.41])
  assert.deepEqual(samples(true), [0.4, null, null, 0.41])
})

test('a chart added to the spec is drawn without touching the panel code', () => {
  const extra = structuredClone(spec)
  extra.sections.push({ title: 'Observers', charts: [{ title: 'Heater gain', unit: '-', unit_right: '', replace: {},
    traces: [{ label: 'K2', source: ['heater_K2_sync'], color: '#1f5fbf', axis: 'left', style: 'line', views: ['twin'], alone: ['twin'] }] }] })
  const p = byTitle(buildPanels(extra, { heater_K2_sync: [0.92, 0.9] }))
  assert.deepEqual(names(p['Heater gain'], 'twin'), ['K2'])
  assert.equal(specProblem({ sections: [{ charts: [{}] }], views: [] }), 'a chart has no title or traces')
})

// ---- App panel: a saved session ---------------------------------------------------------------------------------
import { parseSessionCsv } from './sessionCsv.js'
import { smooth } from './chartSpec.js'

const csv = (rows) => [Object.keys(rows[0]).join(','), ...rows.map((row) => Object.values(row).join(','))].join('\n')
const sessionRows = (extra = () => ({})) => Array.from({ length: 40 }, (_, i) => ({
  t_s: (i * 0.1).toFixed(1), temperature_raw_C: 90 + (i % 3), temperature_filtered_C: 90.5, target_temperature_C: 95,
  heater_duty_pct: 12, diameter_mm: i % 4 === 0 ? 0.4 : '', target_diameter_mm: 0.4, diameter_setpoint_logged_mm: i < 20 ? '' : 0.45,
  spooler_rpm: 30, motor_setpoint_rpm: 30, spooler_duty_pct: 35, extrusion_motor_rpm: 0.2, extruder_rpm_logged: '', fan_duty_pct: 30,
  ...extra(i),
}))
const playback = (rows, view) => {
  const session = parseSessionCsv(csv(rows))
  const panels = byTitle(buildPanels(specs.playback, session.columns, { needData: true, t: session.t }))
  return { session, panels, names: (title) => names(panels[title], view) }
}

test('session without twin: the device charts of the App panel', () => {
  const { panels, names: of, session } = playback(sessionRows(), 'real')
  assert.deepEqual(Object.keys(panels), ['Diameter', 'Temperature', 'Duty cycles', 'Speeds'])
  assert.equal(panels.Temperature.companion, 'heatmap')
  assert.deepEqual(of('Temperature'), ['raw', 'filtered', 'setpoint'])
  assert.deepEqual(of('Diameter'), ['camera', 'camera (5 s mean)', 'setpoint'])
  assert.deepEqual(of('Duty cycles'), ['heater', 'spooler', 'fan'])
  assert.deepEqual(of('Speeds'), ['spooler', 'spooler setpoint', 'extruder'])   // no logged rpm: the command is the extruder line
  const camera = panels.Diameter.series.find((item) => item.name === 'camera').values
  assert.deepEqual(camera, session.diameter)                // gaps hold the last sample, as before
  const setpoint = panels.Diameter.series.find((item) => item.name === 'setpoint').values
  assert.deepEqual([setpoint[0], setpoint[39]], [0.4, 0.45]) // logged setpoint when present, else the target
  assert.deepEqual(setpoint, session.diameterSet)
})

test('session with twin columns: Twin and Compare views', () => {
  const rows = sessionRows(() => ({ temperature_filtered_C_twin: 90, heater_duty_pct_twin: 11, spooler_rpm_twin: 29,
    spooler_duty_pct_twin: 34, fiber_diameter_mm_twin: 0.38, fiber_diameter_mm_sync: 0.4, ig_mm_mean_window: 0.41,
    extruder_rpm_logged: 0.2 }))
  const twin = playback(rows, 'twin')
  assert.deepEqual(twin.names('Temperature'), ['twin', 'setpoint'])
  assert.deepEqual(twin.names('Diameter'), ['twin (inputs only)', 'twin (synced)', 'setpoint'])
  assert.deepEqual(twin.names('Duty cycles'), ['heater (twin)', 'spooler (twin)'])
  assert.deepEqual(twin.names('Speeds'), ['spooler (twin)', 'spooler setpoint', 'extruder'])
  const compare = playback(rows, 'compare')
  assert.deepEqual(compare.names('Temperature'), ['filtered', 'twin', 'setpoint'])
  assert.deepEqual(compare.names('Diameter'), ['camera', 'camera (5 s mean)', 'calibrator', 'twin (synced)', 'setpoint'])
  assert.deepEqual(compare.names('Duty cycles'), ['heater', 'spooler', 'fan', 'heater (twin)', 'spooler (twin)'])
  const noSync = playback(sessionRows(() => ({ fiber_diameter_mm_twin: 0.38 })), 'compare')
  assert.deepEqual(noSync.names('Diameter'), ['camera', 'camera (5 s mean)', 'twin (inputs only)', 'setpoint'])
})

test('failure reaction: smoothed physical against the free twin, with the sources for the table', () => {
  const rows = sessionRows((i) => ({ heater_duty_pct: 10 + (i % 2), heater_duty_pct_twin: 10, temperature_filtered_C_twin: 90,
    spooler_rpm_twin: 30, spooler_duty_pct_twin: 35, fiber_diameter_mm_twin: 0.4, fiber_diameter_mm_sync: 0.4, fault: i > 20 ? 'feed_slip' : '' }))
  const session = parseSessionCsv(csv(rows))
  const panels = buildPanels(specs.reaction, session.columns, { needData: true, t: session.t })
  assert.deepEqual(panels.map((panel) => panel.title), ['Heater duty', 'Temperature reading', 'Spool duty', 'Spool rpm (measured)', 'Diameter'])
  const heater = panels[0].series
  assert.deepEqual(heater.map((item) => [item.name, item.role]), [['physical (5 s mean)', 'physical'], ['twin free', 'twin']])
  assert.deepEqual(heater[0].source, session.duty)
  assert.deepEqual(heater[0].values, smooth(session.t, session.duty, 5))
  assert.ok(Math.abs(heater[0].values[20] - 10.5) < 0.05)
  assert.deepEqual(panels[4].series.map((item) => item.name), ['camera (5 s mean)', 'twin free', 'twin synced'])
  assert.equal(session.faults[0].kind, 'feed_slip')
})
