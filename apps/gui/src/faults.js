// The fault list: GET /api/faults (Supabase table or twin/faults/catalog.py), with the code catalog as fallback
import { useEffect, useState } from 'react'

// Enabled faults of twin/faults/catalog.py: [id, code, group, label, injection, physical]. injection: P physical (a person
// does it), S software (the FrED plays it), T twin only. physical: the FrED 3.0 GUI can emulate it.
export const FAULT_FALLBACK = [
  ['spool_friction', 'F1', 'Winding', 'Spooler friction increase (bearing or gearbox drag)', 'S', true],
  ['encoder_fault', 'F2', 'Winding', 'Encoder count loss and read errors', 'S', true],
  ['supply_sag', 'F3', 'Winding', 'Supply voltage sag (motor and heater)', 'S', true],
  ['heater_power_loss', 'F4', 'Thermal', 'Heater power degradation', 'S', true],
  ['thermistor_drift', 'F5', 'Thermal', 'Thermistor bias (step: connector or leakage fault)', 'S', true],
  ['feed_surging', 'F6', 'Extruder', 'Feed surging (preform voids, intermittent feeding)', 'S', true],
  ['feeder_slip', 'F7', 'Extruder', 'Extruder slip (missed steps)', 'S', true],
  ['camera_degraded', 'F8', 'Measurement', 'Camera reading frozen (lost detection, lighting, occlusion)', 'S', true],
  ['camera_wobble', 'F9', 'Measurement', 'Camera reading oscillation (loose camera or lens)', 'S', true],
  ['fan_failure', 'F10', 'Cooling', 'Cooling fan failure (fan disabled)', 'S', true],
  ['thermal_runaway', 'F11', 'Thermal', 'Heater driver stuck on; fiber break', 'T', false],
].map(([id, code, group, label, injection, physical]) => ({ id, code, group, label, injection, physical, effect: label, twin: [] }))

// Faults hidden from the lists (not in the fault library, or not yet playable) that saved runs may still name
const HIDDEN_LABELS = {
  preform_variation: 'Preform diameter variation (+-10 % every 5 mm)',
  feed_slip: 'Extruder slip (feed x0.7)',
  camera_low_speed: 'Low spool speed disrupting camera readings',
  heater_degraded: 'Heater degraded (60 % power)',
  encoder_missed: 'Encoder missing pulses (20 %)',
  bearing_wear: 'Take-up bearing wear (drive x0.65)',
  fan_degraded: 'Fan degraded (30 % airflow)',
  camera_dropout: 'Camera dropping frames (60 %)',
  camera_bias: 'Camera calibration offset (+0.05 mm)',
  camera_shift: 'Camera calibration shift (+0.08 mm step)',
  nozzle_clog: 'Partial nozzle clog (50 %)',
  belt_slip: 'Belt slip (20 %)',
}

let current = FAULT_FALLBACK
let pending = null

export async function fetchFaults() {
  if (!pending) {
    pending = fetch('/api/faults')
      .then((r) => r.json())
      .then((body) => {
        if (body?.ok && Array.isArray(body.faults) && body.faults.length) current = body.faults
        return current
      })
      .catch(() => current)
  }
  return pending
}

export const faultLabel = (id) => current.find((f) => f.id === id)?.label ?? HIDDEN_LABELS[id] ?? id

export const INJECTION = { P: 'physical', S: 'software', T: 'twin only' }

export function useFaults() {
  const [faults, setFaults] = useState(current)
  useEffect(() => {
    let on = true
    fetchFaults().then((rows) => { if (on) setFaults(rows) })
    return () => { on = false }
  }, [])
  return faults
}
