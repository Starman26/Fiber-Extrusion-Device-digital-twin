import { useEffect, useState } from 'react'
import GameFrame from './GameFrame.jsx'
import PlaybackTwin from './PlaybackTwin.jsx'
import { fixCharts } from './TwinCharts.jsx'
import { findSession, watchSession } from '../share.js'

// The viewer page has no local API: charts come with the run, never from /api/twin/charts
fixCharts()

const TABS = [
  { id: 'figure', label: 'Figure' },
  { id: 'real', label: 'Physical Device' },
  { id: 'twin', label: 'Digital Twin' },
  { id: 'webcam', label: 'Webcam' },
  { id: 'compare', label: 'Compare' },
]
const FRED_ONLY = ['real', 'webcam', 'compare']
const NAME_KEY = 'watch-name'

const PROBLEM = {
  nodb: 'This page is not connected to a database, so it cannot reach the session.',
  missing: 'There is no session with this code. Ask the host for a new link.',
  ended: 'This session has ended.',
}

/** A shared session seen through its link (?s=CODE): type a name, then the host's dashboard, view only. */
export default function Spectator({ code }) {
  // The name this tab used in this session comes first (a reload must not take another tab's name), then the last one typed
  const [name, setName] = useState(() => { try { return sessionStorage.getItem(`${NAME_KEY}-${code}`) || localStorage.getItem(NAME_KEY) || '' } catch { return '' } })
  const [found, setFound] = useState(null)
  const [feed, setFeed] = useState(null)
  const [status, setStatus] = useState({ hostOn: false, viewers: 0, closed: false })
  const [live, setLive] = useState(false)
  const [view, setView] = useState('twin')
  const [fredOn, setFredOn] = useState(false)
  const [game, setGame] = useState(null)

  useEffect(() => {
    let cancel = false
    findSession(code).then((result) => { if (!cancel) setFound(result) })
    return () => { cancel = true }
  }, [code])
  useEffect(() => () => feed?.close(), [feed])

  const problem = found ? PROBLEM[found.state] : ''
  // Leaves the session and goes back to the page without a code (the hosted viewer page asks for one there)
  const exit = () => {
    feed?.close()
    window.location.search = ''
  }
  const join = (event) => {
    event.preventDefault()
    const who = name.trim().slice(0, 40)
    if (!who || !found || problem) return
    try { localStorage.setItem(NAME_KEY, who); sessionStorage.setItem(`${NAME_KEY}-${code}`, who) } catch { /* storage unavailable */ }
    setFeed(watchSession(code, who, { sessionId: found.id, onStatus: (next) => setStatus((current) => ({ ...current, ...next })) }))
  }

  if (!feed) {
    return (
      <div className="playback">
        <main className="screen playback-stage">
          <form className="playback-empty watch-join" onSubmit={join}>
            <h1 className="playback-welcome">Digital Twin Modeler</h1>
            <p>You are joining session <strong className="watch-code">{code}</strong> as a viewer. You will see the run live; only the host can change it.</p>
            {problem ? (
              <>
                <p className="refresh-error">{problem}</p>
                <button type="button" className="playback-pill" onClick={exit}>Use another code</button>
              </>
            ) : (
              <div className="watch-join-row">
                <input className="field-input" value={name} maxLength={40} autoFocus placeholder="Your name" aria-label="Your name" onChange={(e) => setName(e.target.value)} />
                <button type="submit" className="playback-pill active" disabled={!found || !name.trim()}>{found ? 'Join' : 'Looking for the session…'}</button>
                <button type="button" className="playback-pill" onClick={exit}>Use another code</button>
              </div>
            )}
          </form>
        </main>
      </div>
    )
  }

  const tabs = fredOn ? TABS : TABS.filter((item) => !FRED_ONLY.includes(item.id))
  const shown = tabs.some((item) => item.id === view) ? view : 'twin'
  const state = status.closed ? 'The host stopped sharing' : !status.hostOn ? 'Waiting for the host…' : live ? 'Live' : 'The host is not running the twin'
  return (
    <div className="playback">
      <main className="screen playback-stage">
        <div className="playback-twin-keep">
          <GameFrame game={game} player={name.trim()}>
          <div className="view-tabbar shaded unified">
            <span className="twin-map-heading">
              <h1 className="twin-map-title">Digital Twin <span>&amp; Physical Device</span></h1>
            </span>
            <span className="view-tabs" role="tablist" aria-label="Digital twin view">
              {tabs.map((item) => (
                <button key={item.id} type="button" role="tab" aria-selected={shown === item.id} className={shown === item.id ? 'on' : ''} onClick={() => setView(item.id)}>
                  {item.label}
                </button>
              ))}
            </span>
            <span className="view-tabbar-actions watch-status">
              <span className={`watch-dot${live && status.hostOn && !status.closed ? ' on' : ''}`} aria-hidden="true" />
              <span>{state}</span>
              <span className="watch-sep">·</span>
              <span>{name.trim()} · view only</span>
              <span className="watch-sep">·</span>
              <span>{status.viewers} watching</span>
              <button type="button" className="code-toggle watch-exit" title="Leave this session, to join another one with its code" onClick={exit}>Exit</button>
            </span>
          </div>
          <div className="twin-pane-row">
            <div className="twin-pane-main">
              <PlaybackTwin watch={feed} view={shown} onView={setView} onFredOn={setFredOn} onRunning={setLive} onGame={setGame} />
            </div>
          </div>
          </GameFrame>
        </div>
      </main>
    </div>
  )
}
