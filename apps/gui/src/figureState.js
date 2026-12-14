// What the process figure shows at one row: temperature for its colour and a disturbance level (0 = smooth,
// 1 = fully wrinkled) per region. Thresholds sit above the movement of healthy FrED runs of 2026-11-05 to 11-10.
const WINDOW_S = 10
export const CALM = 0.15
export const ROUGH = 0.6 // at or above: very disturbed

const clamp = (v) => Math.min(1, Math.max(0, v))
const ramp = (value, start, full) => (Number.isFinite(value) ? clamp((value - start) / (full - start)) : 0)

function column(data, names) {
  for (const name of names) {
    const values = data.series?.[name]
    if (values?.some(Number.isFinite)) return values
  }
  return null
}

function stats(values, from, to) {
  let n = 0
  let sum = 0
  let squares = 0
  if (values) {
    for (let i = from; i <= to; i++) {
      const v = values[i]
      if (!Number.isFinite(v)) continue
      n += 1
      sum += v
      squares += v * v
    }
  }
  const mean = n ? sum / n : NaN
  return { n, mean, std: n > 1 ? Math.sqrt(Math.max(0, squares / n - mean * mean)) : 0 }
}

// mean |measured - twin| of a duty, as the mean of the difference over the window
function gap(a, b, from, to) {
  if (!a || !b) return NaN
  let n = 0
  let sum = 0
  for (let i = from; i <= to; i++) {
    if (!Number.isFinite(a[i]) || !Number.isFinite(b[i])) continue
    n += 1
    sum += a[i] - b[i]
  }
  return n ? Math.abs(sum / n) : NaN
}

const worst = (...parts) => parts.reduce((best, part) => (part.level > best.level ? part : best), { level: 0, note: '' })

function thermalAt(data, from, to) {
  const measured = column(data, ['temperature_filtered_C', 'measured_temperature', 'temperature_filtered_C_twin'])
  const now = stats(measured, from, to)
  const target = stats(column(data, ['target_temperature_C', 'temperature_setpoint']), to, to).mean
  const duty = column(data, ['heater_duty_pct', 'heater_duty', 'heater_duty_pct_twin'])
  const started = column(data, ['device_started'])
  const closed = started ? started[to] > 0 : data.series?.heater_mode ? data.series.heater_mode[to] === 'closed' : stats(duty, from, to).mean > 0
  let latest = to
  while (measured && latest > from && !Number.isFinite(measured[latest])) latest -= 1
  const temperature = measured ? measured[latest] ?? NaN : NaN
  const out = { value: temperature, temperature, active: closed && target > 40 && now.n > 0, warming: false, level: 0, note: '' }
  if (!out.active) return out
  const mid = (from + to) >> 1
  const span = data.t[to] - data.t[from]
  const slope = span > 0 ? (stats(measured, mid + 1, to).mean - stats(measured, from, mid).mean) / (span / 2) : 0
  if (target - now.mean > 10 && slope > 0.03) {
    return { ...out, warming: true, level: 0.3 * ramp(target - now.mean, 0, 60), note: `${Math.round(target - now.mean)} °C below setpoint, rising` }
  }
  const error = Math.abs(now.mean - target)
  const heaterGap = gap(column(data, ['heater_duty_pct', 'heater_duty']), column(data, ['heater_duty_pct_twin']), from, to)
  const effort = gap(column(data, ['heater_duty_pct']), column(data, ['heater_duty_pct_healthy']), from, to)
  const drift = gap(measured, column(data, ['temperature_filtered_C_healthy']), from, to)
  return {
    ...out,
    ...worst(
      { level: ramp(error, 6, 20), note: `${error.toFixed(0)} °C from setpoint` },
      { level: ramp(now.std, 5, 12), note: `temperature moving ±${now.std.toFixed(1)} °C` },
      { level: ramp(heaterGap, 5, 20), note: `heater effort ${heaterGap.toFixed(0)} points from the twin` },
      { level: ramp(effort, 2, 12), note: `heater effort ${effort.toFixed(0)} points from a healthy run` },
      { level: ramp(drift, 2, 10), note: `${drift.toFixed(0)} °C from a healthy run` },
    ),
  }
}

function windingAt(data, from, to) {
  const measured = column(data, ['spooler_rpm', 'measured_rpm', 'spooler_rpm_twin'])
  const speed = stats(measured, from, to)
  const target = stats(column(data, ['spooler_setpoint_rpm', 'motor_setpoint_rpm', 'rpm_setpoint']), to, to).mean
  const closedFlag = column(data, ['dc_motor_close_loop_enabled'])
  const closed = closedFlag ? closedFlag[to] > 0 : data.series?.motor_mode?.[to] === 'closed'
  const out = { value: speed.n ? measured[to] : NaN, active: speed.n > 0 && speed.mean > 0.5, level: 0, note: '' }
  if (!out.active) {
    return closed && target > 0 ? { ...out, active: true, level: 1, note: 'spool stopped' } : out
  }
  const scale = Math.max(closed && target > 0 ? target : speed.mean, 1)
  const error = closed && target > 0 ? Math.abs(speed.mean - target) / scale : NaN
  const dutyGap = gap(column(data, ['spooler_duty_pct', 'motor_duty']), column(data, ['spooler_duty_pct_twin']), from, to)
  const effort = gap(column(data, ['spooler_duty_pct']), column(data, ['spooler_duty_pct_healthy']), from, to)
  const drift = gap(measured, column(data, ['spooler_rpm_healthy']), from, to) / scale
  return {
    ...out,
    ...worst(
      { level: ramp(error, 0.1, 0.35), note: `speed ${Math.round(error * 100)} % from setpoint` },
      { level: ramp(speed.std / scale, 0.12, 0.5), note: `speed moving ±${Math.round((speed.std / scale) * 100)} %` },
      { level: ramp(dutyGap, 15, 35), note: `motor effort ${Math.round(dutyGap)} points from the twin` },
      { level: ramp(effort, 3, 20), note: `motor effort ${Math.round(effort)} points from a healthy run` },
      { level: ramp(drift, 0.04, 0.2), note: `speed ${Math.round(drift * 100)} % from a healthy run` },
    ),
  }
}

// the diameter reading of one row: IG-028 first, then the camera, then the twin's fiber
const SOURCES = [['ig_mm_mean_window', 0.1], ['diameter_mm', 0.05], ['measured_diameter', 0.05], ['fiber_diameter_mm_twin', 0.05]]

function diameterAt(data, from, to) {
  const extruding = stats(column(data, ['extrusion_motor_rpm', 'feed_rpm', 'extruder_rpm_logged']), to, to).mean > 0
  const rows = to - from + 1
  // the twin's fiber stands in only when the rows carry no measurement at all, never for a sensor that reads nothing
  const sources = SOURCES.slice(0, 3).some(([name]) => data.series?.[name]) ? SOURCES.slice(0, 3) : SOURCES
  const now = sources.map(([name, floor]) => (data.series?.[name]?.[to] > floor ? data.series[name][to] : NaN)).find(Number.isFinite) ?? NaN
  const rest = { value: now, active: false, level: 0, note: '' }
  if (!extruding) return rest
  for (const [name, floor] of sources) {
    const values = data.series?.[name]
    if (!values) continue
    const seen = values.slice(from, to + 1).filter((v) => v > floor)
    if (seen.length < rows / 2) continue
    const window = stats(seen, 0, seen.length - 1)
    const target = stats(column(data, ['target_diameter_mm', 'diameter_setpoint']), to, to).mean
    const healthy = name === 'diameter_mm' ? column(data, ['diameter_mm_healthy']) : null
    const error = target > 0 ? Math.abs(window.mean - target) / target : NaN
    const drift = healthy ? gap(values, healthy, from, to) / window.mean : NaN
    return {
      value: now,
      active: true,
      ...worst(
        { level: ramp(error, 0.2, 0.6), note: `${Math.round(error * 100)} % ${window.mean < target ? 'under' : 'over'} the ${target.toFixed(2)} mm target` },
        { level: ramp(window.std / window.mean, 0.2, 0.8), note: `diameter moving ±${Math.round((window.std / window.mean) * 100)} %` },
        { level: ramp(drift, 0.04, 0.2), note: `${Math.round(drift * 100)} % from a healthy run` },
      ),
    }
  }
  return rest
}

// columns the digital twin predicts, under the names the figure reads
const TWIN_COLUMNS = {
  temperature_filtered_C: 'temperature_filtered_C_twin', heater_duty_pct: 'heater_duty_pct_twin', spooler_rpm: 'spooler_rpm_twin',
  spooler_duty_pct: 'spooler_duty_pct_twin', fiber_diameter_mm_twin: 'fiber_diameter_mm_twin',
}
const INPUTS = ['target_temperature_C', 'temperature_setpoint', 'spooler_setpoint_rpm', 'motor_setpoint_rpm', 'rpm_setpoint', 'device_started',
  'heater_mode', 'motor_mode', 'dc_motor_close_loop_enabled', 'extrusion_motor_rpm', 'feed_rpm', 'extruder_rpm_logged',
  'target_diameter_mm', 'diameter_setpoint']

/** The same run as the digital twin sees it: its predictions with the machine's inputs. */
export function twinSide(data) {
  if (!data?.series) return data
  const series = {}
  for (const name of INPUTS) if (data.series[name]) series[name] = data.series[name]
  for (const [name, from] of Object.entries(TWIN_COLUMNS)) if (data.series[from]) series[name] = data.series[from]
  return { t: data.t, series }
}

/** State of the figure at row `idx` of a run, from the last 10 s of it. */
export function figureState(data, idx) {
  const rest = { active: false, level: 0, note: '' }
  if (!data?.t?.length) {
    return { status: 'Waiting for data', led: 'off', temperature: NaN, alive: false, thermal: rest, winding: rest, diameter: rest }
  }
  const to = Math.min(Math.max(0, idx), data.t.length - 1)
  let from = to
  while (from > 0 && data.t[to] - data.t[from - 1] <= WINDOW_S) from -= 1
  const thermal = thermalAt(data, from, to)
  const winding = windingAt(data, from, to)
  const diameter = diameterAt(data, from, to)
  const parts = [thermal, winding, diameter]
  const peak = Math.max(...[winding, diameter, ...(thermal.warming ? [] : [thermal])].map((part) => part.level))
  const disturbed = peak >= CALM
  const resting = !parts.some((part) => part.active)
  const status = resting ? 'At rest' : disturbed ? 'Disturbed' : thermal.warming ? 'Heating up' : 'Stable'
  const led = peak >= ROUGH ? 'red' : disturbed ? 'yellow' : 'green'
  return { status, led, temperature: thermal.temperature, alive: true, thermal, winding, diameter }
}
