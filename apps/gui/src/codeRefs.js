// References the code editors resolve before the code is saved: @physical.x, @twin.x, @sync.x, @signal.x and
// @session.x stand for a column or a graph name (apps/scripts/twin_symbols.py gives the list and the Python literal
// each one stands for; session.* are the columns of the file open in the App panel). The preset blocks below carry
// these references where a variable goes, so a block is inserted resolved and only the variables are left to change.

export const NAMESPACES = ['physical', 'twin', 'sync', 'signal', 'session']
const REF = /@((?:physical|twin|sync|signal|session)\.[\w.]*)/g

// The @token the caret has just typed: { start, query } or null
export function refAt(text, caret) {
  const before = text.slice(0, caret)
  const match = /@([\w.]*)$/.exec(before)
  if (!match) return null
  const previous = before[match.index - 1]
  if (previous && /[\w"'.]/.test(previous)) return null
  return { start: match.index, query: match[1] }
}

// Symbols for a query: by reference first (prefix, then anywhere), then by the column they stand for
export function matches(symbols, query, limit = 12) {
  const q = query.toLowerCase()
  const scored = []
  for (const symbol of symbols) {
    const ref = symbol.ref.toLowerCase()
    let score
    if (ref.startsWith(q)) score = 0
    else if (ref.includes(q)) score = 1
    else if (q && symbol.insert.toLowerCase().includes(q)) score = 2
    else continue
    scored.push([score, symbol])
  }
  return scored.sort((a, b) => a[0] - b[0]).map(([, symbol]) => symbol).slice(0, limit)
}

// Every @ref that names a symbol becomes its literal; unknown references stay as they are
export function resolve(text, symbols) {
  const byRef = new Map(symbols.map((symbol) => [symbol.ref, symbol.insert]))
  return text.replace(/@([A-Za-z_][\w.]*)/g, (found, ref) => byRef.get(ref) ?? found)
}

// References still in the code (the saved file must be plain Python)
export function unresolved(text) {
  return [...new Set([...text.matchAll(REF)].map((match) => match[0]))]
}

// A block for the caret's line: every line after the first takes the indentation of that line
export function indented(block, prefix) {
  return block.split('\n').map((line, i) => (i === 0 || !line ? line : prefix + line)).join('\n')
}

export const sessionSymbols = (columns) => (columns || []).map((name) => (
  { ref: `session.${name}`, insert: JSON.stringify(name), about: 'column of the open session', files: ['charts_app'] }))

// Preset code per file; only the @variables need changing once inserted
export const BLOCKS = {
  charts: [
    {
      name: 'Heat chart',
      about: 'temperature with the heat map in the Twin and Physical Device views',
      code: `dashboard.add_chart(Chart("Temperature", "°C", unit_right="heater duty %", replace={"twin": "heatmap", "real": "heatmap"}, traces=[
    Trace("measured", @physical.measured_temperature, INK, views=("real", "compare"), alone=("twin", "compare")),
    Trace("twin", @twin.measured_temperature, TWIN, views=("twin", "compare")),
    Trace("setpoint", @physical.temperature_setpoint, RED, style="dashed"),
    Trace("heater duty", @physical.heater_pwm, GREEN, axis="right", views=("real",), alone=("twin",)),
]), section="Temperature Analysis")`,
    },
    {
      name: '1 vs 1',
      about: 'one variable: the machine against the twin, with its setpoint',
      code: `dashboard.add_chart(Chart("Spooler", "rpm", traces=[
    Trace("measured", @physical.measured_rpm, INK, views=("real", "compare"), alone=("twin", "compare")),
    Trace("twin", @twin.measured_rpm, TWIN, views=("twin", "compare")),
    Trace("setpoint", @physical.rpm_setpoint, RED, style="dashed"),
]), section="Actuator Analysis")`,
    },
    {
      name: 'Compare chart',
      about: 'several variables on two axes, free and synced twin',
      code: `dashboard.add_chart(Chart("Diameter and speed", "mm", unit_right="rpm", traces=[
    Trace("camera", @physical.measured_diameter, INK, views=("real", "compare")),
    Trace("twin (synced)", @sync.fiber_diameter, TWIN, views=("twin", "compare")),
    Trace("twin (free)", @twin.fiber_diameter, AMBER, views=("twin",), alone=("twin", "compare")),
    Trace("target", @physical.diameter_setpoint, RED, style="dashed"),
    Trace("spooler rpm", @physical.measured_rpm, BLUE, axis="right", alone=("twin",)),
]), section="Actuator Analysis")`,
    },
    {
      name: 'Empty chart',
      about: 'a chart with one trace to fill in',
      code: `dashboard.add_chart(Chart("Title", "unit", traces=[
    Trace("label", @physical.measured_temperature, INK),
]), section="Temperature Analysis")`,
    },
  ],
  charts_app: [
    {
      name: 'Heat chart',
      about: 'temperature with the heat map drawn next to it',
      code: `dashboard.add_chart(Chart("Temperature", "°C", unit_right="heater duty %", companion="heatmap", traces=[
    Trace("measured", @physical.measured_temperature, INK, views=("real", "compare")),
    Trace("twin (synced)", @sync.measured_temperature, TWIN, views=("twin", "compare")),
    Trace("setpoint", @physical.temperature_setpoint, RED, style="dashed"),
    Trace("heater duty", @physical.heater_pwm, GREEN, axis="right", views=("real",)),
]), section="Temperature Analysis")`,
    },
    {
      name: '1 vs 1',
      about: 'one variable: the session against the synced twin, with its target',
      code: `dashboard.add_chart(Chart("Diameter", "mm", traces=[
    Trace("camera", @physical.measured_diameter, INK, views=("real", "compare"), hold=True),
    Trace("twin (synced)", @sync.fiber_diameter, TWIN, views=("twin", "compare")),
    Trace("target", @physical.diameter_setpoint, RED, style="dashed"),
]), section="Fiber Quality")`,
    },
    {
      name: 'Compare chart',
      about: 'several variables of the session and the twin on one axis',
      code: `dashboard.add_chart(Chart("Duties", "%", traces=[
    Trace("heater", @physical.heater_pwm, GREEN, views=("real", "compare")),
    Trace("heater (twin)", @sync.heater_pwm, TWIN, views=("twin", "compare")),
    Trace("spooler", @physical.motor_pwm, BLUE, views=("real", "compare")),
    Trace("spooler (twin)", @sync.motor_pwm, PURPLE, style="dashed", views=("twin", "compare")),
]), section="Control Effort")`,
    },
    {
      name: 'Reaction chart',
      about: 'Failure Reaction: the physical trace and the twin trace the table compares',
      code: `dashboard.add_chart(Chart("Temperature", "°C", traces=[
    Trace("measured", @physical.measured_temperature, INK, role="physical"),
    Trace("twin free", @twin.measured_temperature, BLUE, role="twin"),
]))`,
    },
    {
      name: 'Empty chart',
      about: 'a chart with one trace to fill in',
      code: `dashboard.add_chart(Chart("Title", "unit", traces=[
    Trace("label", @physical.measured_temperature, INK),
]), section="Fiber Quality")`,
    },
  ],
  graph: [
    {
      name: 'Observe a parameter',
      about: 'a real measurement corrects a state and learns a parameter of its block',
      code: `graph.observe(@signal.measured_temperature, corrects=@twin.heater.T, learns=@twin.heater.K2, poles=(-0.2, -0.005), needs=@signal.heater_pwm)`,
    },
    {
      name: 'Feedback signal',
      about: 'a signal read by an earlier node one step late',
      code: `graph.add_feedback(@signal.measured_temperature, initial=0.0)`,
    },
  ],
}
