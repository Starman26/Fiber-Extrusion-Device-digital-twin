import { useEffect, useMemo, useRef, useState } from 'react'
import { isShadowed } from '../chartSpec.js'
import { CALM, figureState, twinSide } from '../figureState.js'
import { drawFigure } from '../figureGL.js'

const REGIONS = [['thermal', 'Thermal', '°C', 1], ['winding', 'Winding', 'rpm', 1], ['diameter', 'Diameter', 'mm', 2]]
const COLD_C = 20
const HOT_C = 120

const reading = (value, unit, digits) => {
  if (Number.isFinite(value)) return `${value.toFixed(digits)} ${unit}`
  return unit === 'mm' ? 'no fiber' : '—'
}
const levelsOf = (state) => ({ thermal: state.thermal.level, winding: state.winding.level, diameter: state.diameter.level })

/** The process as one shape: colour is temperature, smooth means stable, wrinkles show where it is disturbed.
 * Twin alone: the shape is the digital twin. With the FrED: the shape is the machine and the lines on top its twin. */
export default function ProcessFigure({ data, idx }) {
  const canvasRef = useRef(null)
  const linesRef = useRef(null)
  const [problem, setProblem] = useState('')
  const state = useMemo(() => figureState(data, idx), [data, idx])
  const twin = useMemo(() => (data && isShadowed(data.series) ? figureState(twinSide(data), idx) : null), [data, idx])
  const twinRef = useRef(null)
  twinRef.current = twin && levelsOf(twin)
  const targetRef = useRef(null)
  targetRef.current = {
    heat: Number.isFinite(state.temperature) ? (state.temperature - COLD_C) / (HOT_C - COLD_C) : 0.15,
    alive: state.alive ? 1 : 0,
    ...levelsOf(state),
  }

  useEffect(() => {
    try {
      return drawFigure(canvasRef.current, () => targetRef.current, linesRef.current, () => twinRef.current)
    } catch (error) {
      setProblem(error.message)
      return undefined
    }
  }, [])

  return (
    <div className="figure">
      <div className="figure-stage">
        <div className="figure-shadow" />
        <span className={`figure-led ${state.led}`} title={state.status} aria-label={`Status light: ${state.status}`} role="img" />
        <canvas ref={canvasRef} aria-label={`Process figure: ${state.status}`} role="img" />
        <canvas ref={linesRef} aria-hidden="true" />
        {REGIONS.map(([key, label, unit, digits]) => (
          <div key={key} className={`figure-region ${key}${state[key].level >= CALM ? ' on' : ''}`}>
            <span>{label}</span>
            <strong>{state.alive ? reading(state[key].value, unit, digits) : '—'}</strong>
            {twin && <em>twin {reading(twin[key].value, unit, digits)}</em>}
            {state[key].level >= CALM && <small>{state[key].note}</small>}
          </div>
        ))}
        {problem && <p className="figure-problem">This computer cannot draw the 3D figure: {problem}</p>}
      </div>
      <div className="figure-caption">
        <strong>{state.status}</strong>
        {state.alive && <span>{twin ? 'Shape: FrED · Lines: digital twin' : 'Digital twin'}</span>}
      </div>
    </div>
  )
}
