// The quiz around the twin for whoever only watches (a viewer of a shared session, or the Tester view): on the left
// how many failures are over out of all of them, on the right the ranking of who joined and the mascot, who reacts
// when a failure starts. game: {progress: {done, total}, board: [{name, points, right, answered, me}], alarm, answered}.

import { useEffect, useRef, useState } from 'react'

const MONEY = ['💵', '💰', '🪙', '💵', '🪙']

// A right answer: money falls over the whole screen and the points won float up. It comes when this player's points
// grow on the board, which is when the failure is over: it never tells anyone the answer while the failure is on.
function MoneyRain({ won }) {
  const [bits] = useState(() => Array.from({ length: 46 }, (_, i) => ({
    sign: MONEY[i % MONEY.length],
    left: Math.random() * 100,
    delay: Math.random() * 1.4,
    fall: 2.2 + Math.random() * 1.8,
    size: 22 + Math.random() * 26,
    spin: (Math.random() < 0.5 ? -1 : 1) * (180 + Math.random() * 540),
    sway: (Math.random() - 0.5) * 120,
  })))
  return (
    <div className="game-rain" aria-hidden="true">
      {bits.map((b, i) => (
        <span
          key={i}
          className="game-rain-bit"
          style={{ left: `${b.left}%`, fontSize: b.size, animationDelay: `${b.delay}s`, animationDuration: `${b.fall}s`, '--spin': `${b.spin}deg`, '--sway': `${b.sway}px` }}
        >
          {b.sign}
        </span>
      ))}
      <span className="game-rain-won">+{won}</span>
    </div>
  )
}

// A failure arrives: the screen blurs and a wheel of fortune spins, slows down and lands on the star at the top,
// then asks the question. Every slot is a "?" so it tells nothing about which failure it is. A click closes it.
const SLOTS = 12
// Its sound: src/assets/sounds/wheel.mp3, if there is one (the glob finds nothing otherwise, and the wheel spins in silence)
const WHEEL_SOUND = Object.values(import.meta.glob('../assets/sounds/wheel.mp3', { eager: true, query: '?url', import: 'default' }))[0] || null
// The clock ticking while this player has not answered: src/assets/sounds/tictac.mp3, in a loop
const TICK_SOUND = Object.values(import.meta.glob('../assets/sounds/tictac.mp3', { eager: true, query: '?url', import: 'default' }))[0] || null
const WHEEL_COLORS = ['#4b1891', '#ffbf4d', '#7a4bc0', '#ffffff']
function slotPath(i, r = 140) {
  const a0 = ((i - 0.5) / SLOTS) * 2 * Math.PI - Math.PI / 2
  const a1 = ((i + 0.5) / SLOTS) * 2 * Math.PI - Math.PI / 2
  return `M0 0L${r * Math.cos(a0)} ${r * Math.sin(a0)}A${r} ${r} 0 0 1 ${r * Math.cos(a1)} ${r * Math.sin(a1)}Z`
}
function FailureWheel({ onDone }) {
  const [turn] = useState(() => 360 * 6 + (Math.random() - 0.5) * 16) // lands on slot 0, a little off its centre
  useEffect(() => {
    if (!WHEEL_SOUND) return undefined
    const sound = new Audio(WHEEL_SOUND)
    sound.volume = 0.8
    sound.play().catch(() => {}) // a browser may refuse sound before the page was clicked: the wheel still spins
    return () => { sound.pause(); sound.src = '' } // closed (click, failure over, 4.8 s): the sound stops with it
  }, [])
  return (
    <div className="game-wheel" onClick={onDone} role="presentation">
      <div className="game-wheel-box">
        <span className="game-wheel-pointer" aria-hidden="true" />
        <svg className="game-wheel-disc" viewBox="-150 -150 300 300" style={{ '--turn': `${turn}deg` }} aria-hidden="true">
          <circle r="148" fill="#2a0d55" />
          {Array.from({ length: SLOTS }, (_, i) => {
            const fill = i === 0 ? '#ffbf4d' : WHEEL_COLORS[i % WHEEL_COLORS.length]
            const ink = fill === '#ffffff' || fill === '#ffbf4d' ? '#4b1891' : '#ffffff'
            const a = (i / SLOTS) * 360
            return (
              <g key={i}>
                <path d={slotPath(i)} fill={fill} stroke="#2a0d55" strokeWidth="2" />
                <text transform={`rotate(${a}) translate(0 -105)`} textAnchor="middle" dominantBaseline="middle" fill={ink} fontSize={i === 0 ? 26 : 22} fontWeight="800">
                  {i === 0 ? '★' : '?'}
                </text>
              </g>
            )
          })}
          {Array.from({ length: SLOTS }, (_, i) => {
            const a = ((i + 0.5) / SLOTS) * 2 * Math.PI - Math.PI / 2
            return <circle key={`b${i}`} cx={143 * Math.cos(a)} cy={143 * Math.sin(a)} r="3.5" fill="#fff6c9" className="game-wheel-bulb" style={{ animationDelay: `${(i % 2) * 0.3}s` }} />
          })}
          <circle r="26" fill="#2a0d55" stroke="#ffbf4d" strokeWidth="4" />
          <text textAnchor="middle" dominantBaseline="middle" fill="#ffbf4d" fontSize="20" fontWeight="800">F</text>
        </svg>
      </div>
      <p className="game-wheel-ask">Which failure will it be?</p>
    </div>
  )
}

function Mascot({ mood }) {
  return (
    <svg className={`game-mascot ${mood}`} viewBox="0 0 120 110" aria-hidden="true">
      <ellipse className="game-mascot-shadow" cx="60" cy="104" rx="38" ry="5" />
      <g className="game-mascot-body">
        <circle cx="60" cy="56" r="46" fill="#fff" stroke="#1a1a1a" strokeWidth="2.5" />
        <ellipse cx="44" cy="44" rx="11" ry={mood === 'alert' ? 15 : 13} fill="#1a1a1a" />
        <ellipse cx="76" cy="44" rx="11" ry={mood === 'alert' ? 15 : 13} fill="#1a1a1a" />
        <g className="game-mascot-pupils">
          <circle cx="47" cy="41" r="4.2" fill="#fff" />
          <circle cx="79" cy="41" r="4.2" fill="#fff" />
        </g>
        <rect className="game-mascot-lid" x="30" y="28" width="60" height="32" fill="#fff" />
        <path
          d="M60 68c-6-7-14-8-21-4-6 3-9 0-11-4-1 8 4 14 12 15 8 1 14-2 20-6 6 4 12 7 20 6 8-1 13-7 12-15-2 4-5 7-11 4-7-4-15-3-21 4z"
          fill="#1a1a1a"
        />
        {mood === 'happy' && <path d="M50 84q10 7 20 0" fill="none" stroke="#1a1a1a" strokeWidth="2.5" strokeLinecap="round" />}
        {mood === 'alert' && <ellipse cx="60" cy="86" rx="5" ry="6" fill="#1a1a1a" />}
      </g>
    </svg>
  )
}

// off: the frame is not shown, but the tree stays the same so the twin inside is never mounted again
// The sidebar's two views: the people who joined, and the agents that answer the same failures (rows with agent: true)
const SIDE_TABS = [['players', 'Players'], ['agents', 'Agents']]

function Ranking({ rows, current, empty }) {
  return (
    <ol className="game-board">
      {rows.length === 0 && <li className="game-board-empty">{empty}</li>}
      {rows.map((b, i) => (
        <li key={b.id || b.name} className={`game-player${b.me ? ' me' : ''}${i === 0 && b.points > 0 ? ' lead' : ''}`}>
          <span className="game-player-line">
            <span className="game-rank">{i + 1}.</span>
            <span className="game-name" title={b.name}>{b.name}</span>
            {current && <span className={`game-check${b.now ? ' on' : ''}`} title={b.now ? 'Answered' : 'Still thinking'}>{b.now ? '✓' : '…'}</span>}
            <span className="game-points">{b.points}</span>
          </span>
          <span className="game-player-sub">{b.right} out of {b.answered} right</span>
        </li>
      ))}
    </ol>
  )
}

const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

// player: the name this screen joined with, shown in the top bar
export default function GameFrame({ game, player = '', off = false, children }) {
  const { done = 0, total = 0 } = game?.progress || {}
  const share = total ? Math.min(1, done / total) : 0
  const finished = total > 0 && done >= total && !game?.alarm
  const mood = game?.alarm ? 'alert' : finished ? 'happy' : 'idle'
  const board = game?.board || []
  const me = board.find((b) => b.me) || null
  // Points of this player as last seen: undefined until the first board (who joins late does not get a rain for the past)
  const seen = useRef(undefined)
  const [rain, setRain] = useState(null) // {key, won}
  // The wheel, each time a failure starts
  const [wheel, setWheel] = useState(null)
  const alarmOn = Boolean(game?.alarm)
  const wasOn = useRef(false)
  useEffect(() => {
    const started = alarmOn && !wasOn.current
    wasOn.current = alarmOn
    if (!started || off) return undefined
    setWheel(Date.now())
    const timer = setTimeout(() => setWheel(null), 4800) // the whole effect lasts under 5 s
    return () => clearTimeout(timer)
  }, [alarmOn]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!alarmOn) setWheel(null) }, [alarmOn])
  // Tic-tac from the end of the wheel until this player answers (or the failure is over); faster in the last 10 s
  const ticking = alarmOn && !game?.answered && !wheel && !off
  const hurry = Number.isFinite(game?.left) && game.left <= 10
  const tick = useRef(null)
  useEffect(() => {
    if (!ticking || !TICK_SOUND) return undefined
    const sound = new Audio(TICK_SOUND)
    sound.loop = true
    sound.volume = 0.6
    tick.current = sound
    sound.play().catch(() => {})
    return () => { sound.pause(); sound.src = ''; tick.current = null }
  }, [ticking])
  useEffect(() => { if (tick.current) tick.current.playbackRate = hurry ? 1.5 : 1 }, [hurry, ticking])
  const points = me ? me.points : null
  useEffect(() => {
    if (points === null) return undefined
    const before = seen.current
    seen.current = points
    if (before === undefined || points <= before || off) return undefined
    setRain({ key: Date.now(), won: points - before })
    const timer = setTimeout(() => setRain(null), 4500)
    return () => clearTimeout(timer)
  }, [points]) // eslint-disable-line react-hooks/exhaustive-deps
  const players = board.filter((b) => !b.agent)
  const agents = board.filter((b) => b.agent)
  const [tab, setTab] = useState('players')
  const current = game?.alarm ? game.current : null
  const waiting = current ? current.players - current.answered : 0
  const say = game?.alarm
    ? (game.answered ? (waiting > 0 ? `Answer locked in. Waiting for ${waiting} more…` : 'Answer locked in!') : 'A failure! Which one is it?')
    : finished ? 'All failures found. Well played!'
      : total ? `${total - done} to go. Watch the charts…` : 'Waiting for the first failure…'
  return (
    <div className={`game-frame${off ? ' off' : ''}`}>
      {rain && <MoneyRain key={rain.key} won={rain.won} />}
      {wheel && <FailureWheel key={wheel} onDone={() => setWheel(null)} />}
      <div className="game-top" hidden={off}>
        <h1 className="game-top-title">
          The Wheel of{' '}
          <span className="game-gold">
            FrEDtune
            <span className="game-spark s1" aria-hidden="true">✦</span>
            <span className="game-spark s2" aria-hidden="true">✦</span>
            <span className="game-spark s3" aria-hidden="true">✦</span>
          </span>
        </h1>
        {player && (
          <span className="game-top-player" title="You are playing as">
            <span className="game-top-avatar" aria-hidden="true">{player.trim().charAt(0).toUpperCase()}</span>
            <span className="game-top-name">{player}</span>
            {me && <span className="game-top-points">{me.points} pts</span>}
          </span>
        )}
      </div>
      <div className="game-body">
        <div className="game-meter" hidden={off} role="progressbar" aria-label="Failures over" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
          <span className="game-meter-count">{done}<small>/{total}</small></span>
          <div className="game-meter-track">
            <div className="game-meter-fill" style={{ height: `${share * 100}%` }} />
            {Array.from({ length: Math.max(0, total - 1) }, (_, i) => (
              <span key={i} className="game-meter-tick" style={{ bottom: `${((i + 1) / total) * 100}%` }} />
            ))}
          </div>
        </div>
        <div className="game-stage">{children}</div>
        <aside className="game-side" hidden={off}>
          <div className="game-tabs" role="tablist" aria-label="Ranking">
            {SIDE_TABS.map(([id, label]) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} className={`game-tab${tab === id ? ' on' : ''}`} onClick={() => setTab(id)}>
                {label}<span className="game-tab-count">{(id === 'agents' ? agents : players).length}</span>
              </button>
            ))}
          </div>
          <Ranking rows={tab === 'agents' ? agents : players} current={current} empty={tab === 'agents' ? 'No agents in this session' : 'No players yet'} />
          <div className="game-host">
            <p className={`game-say${game?.alarm ? ' alert' : ''}`} aria-live="polite">{say}</p>
            <Mascot mood={mood} />
          </div>
        </aside>
      </div>
      <div className="game-bottom" hidden={off}>
        {game?.alarm
          ? (
            <span className="game-bottom-alarm">
              A failure has been injected
              {current && <span className="game-bottom-count"> · {current.answered} of {current.players} answered</span>}
              {Number.isFinite(game.left) && !game.answered && (
                <span className={`game-bottom-left${game.left <= 10 ? ' hurry' : ''}`}> · {clock(game.left)} left to answer</span>
              )}
            </span>
          )
          : <span>{total ? `${done} of ${total} failures over` : 'No failures yet'}</span>}
      </div>
    </div>
  )
}
