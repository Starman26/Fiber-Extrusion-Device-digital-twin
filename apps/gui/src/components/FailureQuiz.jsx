import { useEffect, useState } from 'react'
import { faultLabel, useFaults } from '../faults.js'

const secs = (ms) => `${(ms / 1000).toFixed(1)} s`
const mmss = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`

/**
 * The Failure side of someone who only watches (a viewer of a shared session, or the Tester view): when a failure
 * starts, choose which one it is. alarm: {id} while one is active. mine: {answer, ms} once answered. The time from the
 * alarm to Confirm and what was opened meanwhile are recorded by PlaybackTwin; onPick tells it each choice tried.
 */
export default function FailureQuiz({ alarm, mine, onAnswer, onPick = () => {} }) {
  const faults = useFaults()
  const [choice, setChoice] = useState('')
  const [since, setSince] = useState(0)
  const [now, setNow] = useState(0)
  useEffect(() => {
    setChoice('')
    if (!alarm) return undefined
    setSince(Date.now())
    setNow(Date.now())
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [alarm?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const groups = [...new Set(faults.map((f) => f.group))]
  const pick = (id) => { setChoice(id); onPick(id) }
  return (
    <section className="gui-block failure-panel failure-quiz">
      <div className="gui-head diameter-line">
        <span className="gui-toggle">{alarm && !mine ? 'Choose which failure is happening' : 'Failure'}</span>
      </div>
      {!alarm && !mine && <p className="gui-label quiz-note">No failure right now. When one is injected the screen turns red and you choose here which one it is.</p>}
      {mine && (
        <p className="gui-label quiz-note">
          Answer recorded: <strong>{faultLabel(mine.answer)}</strong> · {secs(mine.ms)} after the alarm.
          {alarm ? ' Keep watching: the failure is still on.' : ''}
        </p>
      )}
      {alarm && !mine && (
        <>
          <p className="gui-label quiz-note">Look at the charts and the readings, pick the failure and confirm. Your time counts from the alarm: {mmss(Math.max(0, now - since))}.</p>
          <div className="quiz-list" role="radiogroup" aria-label="Which failure is happening">
            {groups.map((group) => (
              <div key={group} className="quiz-group">
                <span className="twin-version-sub">{group}</span>
                {faults.filter((f) => f.group === group).map((f) => (
                  <button key={f.id} type="button" role="radio" aria-checked={choice === f.id} className={`pick-item${choice === f.id ? ' active' : ''}`} onClick={() => pick(f.id)}>
                    {f.label}
                  </button>
                ))}
              </div>
            ))}
          </div>
          <div className="gui-row">
            <button type="button" className="playback-pill active" disabled={!choice} onClick={() => onAnswer(choice)}>Confirm</button>
            <span className="gui-label">{choice ? 'One answer per failure: it cannot be changed.' : 'Pick one.'}</span>
          </div>
        </>
      )}
    </section>
  )
}

function download(answers) {
  const blob = new Blob([JSON.stringify(answers, null, 2)], { type: 'application/json' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `failure_answers_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

/** For the host, under its failure queue: what the tester and each viewer answered next to the failure that was really on, and the whole record as JSON. */
export function AnswerList({ answers }) {
  if (!answers.length) return null
  return (
    <section className="gui-block failure-panel failure-answers">
      <div className="gui-head diameter-line">
        <span className="gui-toggle">Answers · {answers.length}</span>
        <button type="button" className="playback-pill" title="Answers, times and what each one opened before answering" onClick={() => download(answers)}>Download JSON</button>
      </div>
      <div className="failure-queue">
        {answers.slice().reverse().map((a, i) => (
          <div key={`${a.who}-${a.run}-${a.fault_id}-${i}`} className="failure-item">
            <span className="failure-text">
              <strong>{a.who} · {secs(a.response_ms)}</strong>
              <span className="gui-label">Answered: {faultLabel(a.answer)}</span>
              <span className="gui-label">Real failure: {a.truth ? faultLabel(a.truth) : 'unknown'}</span>
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}
