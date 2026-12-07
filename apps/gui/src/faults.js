// The fault list: GET /api/faults (Supabase table or twin/faults/catalog.py), with the code catalog as fallback
import { useEffect, useState } from 'react'

export const FAULT_FALLBACK = [
  ['heater_degraded', 'Thermal', 'Heater degraded (60 % power)', true],
  ['thermistor_drift', 'Thermal', 'Temperature sensor drift (+8 °C)', true],
  ['feed_slip', 'Extruder', 'Feed slip / starvation (30 % lost)', true],
  ['nozzle_clog', 'Extruder', 'Partial nozzle clog (50 %)', false],
  ['bearing_wear', 'Winding', 'Take-up bearing wear (drive x0.65)', true],
  ['encoder_missed', 'Winding', 'Encoder missing pulses (20 %)', true],
  ['belt_slip', 'Winding', 'Belt slip (20 %)', false],
  ['fan_degraded', 'Cooling', 'Fan degraded (30 % airflow)', true],
  ['camera_bias', 'Measurement', 'Camera calibration offset (+0.05 mm)', true],
  ['camera_dropout', 'Measurement', 'Camera dropping frames (60 %)', true],
].map(([id, group, label, physical]) => ({ id, group, label, physical, effect: label, twin: [] }))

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

export const faultLabel = (id) => current.find((f) => f.id === id)?.label ?? id

export function useFaults() {
  const [faults, setFaults] = useState(current)
  useEffect(() => {
    let on = true
    fetchFaults().then((rows) => { if (on) setFaults(rows) })
    return () => { on = false }
  }, [])
  return faults
}
