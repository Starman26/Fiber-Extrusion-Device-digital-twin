import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { chartAt } from './chartFocus.js'

const read = (name) => readFileSync(new URL(`../../../twin/charts/${name}`, import.meta.url), 'utf8')
const at = (text, needle) => chartAt(text, text.indexOf(needle) + 1)

test('app panel: charts, sections and the two dashboards', () => {
  const app = read('app_panel.py')
  assert.deepEqual(at(app, 'Trace("spooler", "spooler_rpm", INK'), { dashboard: 'playback', section: 'Control Effort', chart: 'Speeds' })
  assert.equal(at(app, 'SMOOTH_S = 5.0'), null)                               // between the two functions
  assert.deepEqual(at(app, 'dashboard.add_section("Control Effort")'), { dashboard: 'playback', section: 'Control Effort', chart: '' })
  assert.deepEqual(at(app, 'physical("spooler_duty_pct"'), { dashboard: 'reaction', section: 'Failure Reaction', chart: 'Spool duty' })
  assert.equal(at(app, 'PLAYBACK_VIEWS ='), null)
})

test('twin panel: chart functions and the lines that add them', () => {
  const twin = read('twin_panel.py')
  const spooler = { dashboard: '', section: 'Actuator Analysis', chart: 'DC Spooling Motor' }
  assert.deepEqual(at(twin, 'Trace("open loop rpm"'), spooler)
  assert.deepEqual(at(twin, 'dashboard.add_chart(spooler())'), spooler)
  assert.equal(at(twin, 'camera = ("diameter_mm"').chart, 'Diameter')
  assert.equal(at(twin, 'dashboard.add_section("Temperature Analysis")').section, 'Temperature Analysis')
})
