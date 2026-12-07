// Session CSV from data_retrieval.py, ~0.1 s per row. Only temperature columns are required.

const ALIASES = {
  t: ['t_s', 'time_s'],
  raw: ['temperature_raw_C', 'temperature_raw'],
  filtered: ['temperature_filtered_C', 'measured_temperature'],
  setpoint: ['temperature_setpoint_logged_C', 'temperature_setpoint', 'target_temperature_C'],
  duty: ['heater_duty_pct', 'heater_duty'],
  diameter: ['diameter_mm'],
  diameterSet: ['diameter_setpoint_logged_mm'],
  diameterTarget: ['target_diameter_mm'],
  // Keyence IG-028, 0.6 s mean
  diameterIg: ['ig_mm_mean_window'],
  spooler: ['spooler_rpm'],
  spoolerSet: ['spooler_setpoint_rpm'],
  motorSet: ['motor_setpoint_rpm'],
  spoolerDuty: ['spooler_duty_pct'],
  extrusion: ['extrusion_motor_rpm', 'feed_rpm'],
  extruder: ['extruder_rpm_logged'],
  fan: ['fan_duty_logged_pct'],
  fanCmd: ['fan_duty_pct', 'fan_duty'],
}

// Twin measurements a run can carry, by run type. FrED + twin ('shadow') runs add <column>_twin (free twin) and
// <column>_sync (synced twin, observers) next to the device columns; twin-alone runs write the model outputs under
// the device names. Shown in the App title bar next to the twin version.
const SHADOW_MEASUREMENTS = [
  ['Temperature · free twin', 'temperature_filtered_C_twin'],
  ['Heater duty · free twin', 'heater_duty_pct_twin'],
  ['Spool rpm · free twin', 'spooler_rpm_twin'],
  ['Spool duty · free twin', 'spooler_duty_pct_twin'],
  ['Diameter · free twin', 'fiber_diameter_mm_twin'],
  ['Temperature · synced', 'temperature_filtered_C_sync'],
  ['Spool rpm · synced', 'spooler_rpm_sync'],
  ['Diameter · synced', 'fiber_diameter_mm_sync'],
  ['Diameter level k_sync', 'k_sync'],
  ['Residual camera − twin', 'residual_mm'],
  ['Heater gain K2 · observer', 'heater_K2_sync'],
  ['Motor gain K · observer', 'motor_K_sync'],
]
const ALONE_MEASUREMENTS = [
  ['Temperature', 'temperature_filtered_C'],
  ['Hot-end temperature', 'hot_end_temperature_C'],
  ['Heater duty', 'heater_duty_pct'],
  ['Spool rpm', 'spooler_rpm'],
  ['Spool duty', 'spooler_duty_pct'],
  ['Diameter', 'fiber_diameter_mm'],
  ['Filament temperature', 'filament_temperature_C'],
  ['Feed / take-up speed', 'take_up_speed_mm_s'],
  ['Health index', 'HI'],
]

function twinInfo(header, columns, firstText) {
  const version = firstText('twin_version') || null
  const runType = firstText('twin_run') || null
  const has = (name) => columns[header.indexOf(name)]?.some(Number.isFinite)
  const list = runType === 'alone' ? ALONE_MEASUREMENTS : SHADOW_MEASUREMENTS
  const measurements = list.filter(([, name]) => header.includes(name) && has(name)).map(([label]) => label)
  if (firstText('fault_twin')) measurements.push('Faults injected in the twin')
  if (!version && !runType && !measurements.length) return null // plain device session
  return { version, run: runType || (measurements.length ? 'shadow' : null), measurements }
}

// Twin columns (runs saved from the Digital Twin tab)
const TWIN = {
  temperature: ['temperature_filtered_C_twin'],
  heaterDuty: ['heater_duty_pct_twin'],
  spooler: ['spooler_rpm_twin'],
  spoolerDuty: ['spooler_duty_pct_twin'],
  diameter: ['fiber_diameter_mm_twin'],
  diameterSync: ['fiber_diameter_mm_sync'],
  residual: ['residual_mm'],
}

const READOUT = [
  ['temperature_kp', 'temperature Kp', '', 'gain'],
  ['temperature_ki', 'temperature Ki', '', 'gain'],
  ['temperature_kd', 'temperature Kd', '', 'gain'],
  ['target_temperature_C', 'target temperature', '°C', 'temp'],
  ['heater_open_loop_pwm_pct', 'heater open loop', '%', 'pct'],
  ['motor_kp', 'motor Kp', '', 'gain'],
  ['motor_ki', 'motor Ki', '', 'gain'],
  ['motor_kd', 'motor Kd', '', 'gain'],
  ['motor_setpoint_rpm', 'motor setpoint', 'rpm', 'rpm'],
  ['dc_motor_open_loop_pwm_pct', 'motor open loop', '%', 'pct'],
  ['extrusion_motor_rpm', 'extrusion', 'rpm', 'rpm'],
  ['fan_duty_pct', 'fan command', '%', 'pct'],
  ['target_diameter_mm', 'target diameter', 'mm', 'mm'],
  ['diameter_coefficient_mm_per_px', 'diameter coefficient', 'mm/px', 'coef'],
  ['device_started', 'device', '', 'bool'],
  ['heater_open_loop_enabled', 'heater loop', '', 'bool'],
  ['dc_motor_open_loop_enabled', 'motor open loop on', '', 'bool'],
  ['dc_motor_close_loop_enabled', 'motor closed loop', '', 'bool'],
  ['camera_feedback_enabled', 'camera feedback', '', 'bool'],
  ['cam_erode', 'erode', '', 'bool'],
  ['cam_dilate', 'dilate', '', 'bool'],
  ['cam_gaussian', 'gaussian', '', 'bool'],
  ['cam_binary', 'binary', '', 'bool'],
  ['cam_canny_lower', 'canny lower', '', 'int'],
  ['cam_canny_upper', 'canny upper', '', 'int'],
  ['cam_hough_threshold', 'hough', '', 'int'],
]

function splitCsv(line) {
  const out = []
  let cur = ''
  let quoted = false
  for (let i = 0; i < line.length; i++) {
    const ch = line[i]
    if (quoted) {
      if (ch === '"') {
        if (line[i + 1] === '"') { cur += '"'; i++ }
        else quoted = false
      } else cur += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') { out.push(cur); cur = '' }
    else cur += ch
  }
  out.push(cur)
  return out
}

function column(header, names) {
  for (const name of names) {
    const i = header.indexOf(name)
    if (i >= 0) return i
  }
  return -1
}

function num(cell) {
  if (cell == null || cell === '') return NaN
  const n = Number(cell)
  return Number.isFinite(n) ? n : NaN
}

function read(cells, index) {
  return index < 0 ? NaN : num(cells[index])
}

function prefer(primary, fallback) {
  return Number.isFinite(primary) ? primary : fallback
}

function hold(values) {
  let last = NaN
  for (let i = 0; i < values.length; i++) {
    if (Number.isFinite(values[i])) last = values[i]
    else if (Number.isFinite(last)) values[i] = last
  }
  return values
}

function asValue(cell, kind) {
  if (cell == null || String(cell).trim() === '') return null
  const text = String(cell).trim()
  if (kind === 'bool') {
    if (/^(1|true|on|yes)$/i.test(text)) return true
    if (/^(0|false|off|no)$/i.test(text)) return false
    return null
  }
  const n = Number(text)
  return Number.isFinite(n) ? n : null
}

// Contiguous rows with the same "fault" value form one window.
function faultWindows(t, names) {
  const out = []
  let open = null
  for (let i = 0; i < t.length; i++) {
    const kind = names[i]
    if (open && kind !== open.kind) { out.push(open); open = null }
    if (kind && !open) open = { kind, t0: t[i], t1: t[i] }
    if (open) open.t1 = t[i]
  }
  if (open) out.push(open)
  return out
}

function holdValue(values) {
  let last = null
  for (let i = 0; i < values.length; i++) {
    if (values[i] != null) last = values[i]
    else if (last != null) values[i] = last
  }
  return values
}

export function parseSessionCsv(text) {
  const lines = String(text).replace(/^\uFEFF/, '').split(/\r?\n/).filter((line) => line.trim())
  if (lines.length < 2) throw new Error('The CSV has no rows.')
  const header = splitCsv(lines[0]).map((name) => name.trim())
  const iT = column(header, ALIASES.t)
  const iFiltered = column(header, ALIASES.filtered)
  const iRaw = column(header, ALIASES.raw)
  const iSet = column(header, ALIASES.setpoint)
  const iDuty = column(header, ALIASES.duty)
  const iDiameter = column(header, ALIASES.diameter)
  const iDiameterSet = column(header, ALIASES.diameterSet)
  const iDiameterTarget = column(header, ALIASES.diameterTarget)
  const iDiameterIg = column(header, ALIASES.diameterIg)
  const iSpooler = column(header, ALIASES.spooler)
  const iSpoolerSet = column(header, ALIASES.spoolerSet)
  const iMotorSet = column(header, ALIASES.motorSet)
  const iSpoolerDuty = column(header, ALIASES.spoolerDuty)
  const iExtrusion = column(header, ALIASES.extrusion)
  const iExtruder = column(header, ALIASES.extruder)
  const iFan = column(header, ALIASES.fan)
  const iFanCmd = column(header, ALIASES.fanCmd)
  const readoutIndex = READOUT.map(([name]) => header.indexOf(name))
  const twinIndex = Object.entries(TWIN).map(([key, names]) => [key, column(header, names)]).filter(([, i]) => i >= 0)
  const twinValues = Object.fromEntries(twinIndex.map(([key]) => [key, []]))
  const iFault = column(header, ['fault', 'fault_twin'])
  const faultNames = []
  if (iT < 0 || iFiltered < 0) throw new Error('This CSV has no FrED temperature column (temperature_filtered_C).')

  const t = []
  const raw = []
  const filtered = []
  const setpoint = []
  const duty = []
  const diameter = []
  const diameterSet = []
  const diameterIg = []
  const spooler = []
  const spoolerSet = []
  const spoolerDuty = []
  const extrusion = []
  const extruder = []
  const fan = []
  const fanCmd = []
  const readoutValues = READOUT.map(() => [])
  const columns = header.map(() => [])   // every column as numbers, for the charts declared in twin/charts
  let nTemp = 0
  for (let r = 1; r < lines.length; r++) {
    const cells = splitCsv(lines[r])
    const time = num(cells[iT])
    if (!Number.isFinite(time)) continue
    const rawV = num(cells[iRaw])
    const filteredV = num(cells[iFiltered])
    t.push(time)
    for (let c = 0; c < header.length; c++) columns[c].push(num(cells[c]))
    raw.push(rawV)
    filtered.push(filteredV)
    setpoint.push(num(cells[iSet]))
    duty.push(num(cells[iDuty]))
    diameter.push(read(cells, iDiameter))
    diameterSet.push(prefer(read(cells, iDiameterSet), read(cells, iDiameterTarget)))
    diameterIg.push(read(cells, iDiameterIg))
    spooler.push(read(cells, iSpooler))
    spoolerSet.push(prefer(read(cells, iSpoolerSet), read(cells, iMotorSet)))
    spoolerDuty.push(read(cells, iSpoolerDuty))
    extrusion.push(read(cells, iExtrusion))
    extruder.push(read(cells, iExtruder))
    fan.push(read(cells, iFan))
    fanCmd.push(read(cells, iFanCmd))
    for (const [key, i] of twinIndex) twinValues[key].push(read(cells, i))
    if (iFault >= 0) faultNames.push(String(cells[iFault] ?? '').trim())
    for (let c = 0; c < READOUT.length; c++) {
      readoutValues[c].push(readoutIndex[c] < 0 ? null : asValue(cells[readoutIndex[c]], READOUT[c][3]))
    }
    if (Number.isFinite(filteredV) || Number.isFinite(rawV)) nTemp++
  }
  if (t.length < 2 || !nTemp) throw new Error('This session has no temperature samples.')
  // twin is null for plain device sessions
  const twinFound = Object.entries(twinValues).filter(([, values]) => values.some(Number.isFinite))
  const twin = twinFound.length ? Object.fromEntries(twinFound) : null
  const firstText = (name) => {
    const i = header.indexOf(name)
    if (i < 0) return ''
    for (let r = 1; r < lines.length; r++) {
      const value = String(splitCsv(lines[r])[i] ?? '').trim()
      if (value) return value
    }
    return ''
  }
  const faults = iFault >= 0 ? faultWindows(t, faultNames) : []
  return {
    twin,
    twinRun: twinInfo(header, columns, firstText),
    columns: Object.fromEntries(header.map((name, c) => [name, columns[c]]).filter(([name, values]) => name && values.some(Number.isFinite))),
    faults: faults.length ? faults : null,
    t, raw, filtered, setpoint, duty,
    diameter: hold(diameter),
    diameterSet,
    diameterIg,
    spooler: hold(spooler),
    spoolerSet,
    spoolerDuty: hold(spoolerDuty),
    extrusion: hold(extrusion),
    extruder: hold(extruder),
    fan: hold(fan),
    fanCmd: hold(fanCmd),
    readout: READOUT.map(([column, label, unit, kind], i) => ({
      column, label, unit, kind, values: holdValue(readoutValues[i]),
    })).filter((field) => field.values.some((value) => value != null)),
  }
}
