import { useEffect, useRef, useState } from 'react'
import { fetchTwinVersion, findVersion, useTwinVersion } from '../twinVersion.js'

function when(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

// Pill that opens a small panel under it (above it with up, for a bottom bar); closes on an outside click or Escape
function BadgePopover({ label, title, className = '', up = false, children }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const close = (event) => { if (!box.current?.contains(event.target)) setOpen(false) }
    const key = (event) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', key)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', key) }
  }, [open])
  return (
    <span className={`twin-version${up ? ' up' : ''}`} ref={box}>
      <button type="button" className={`twin-version-pill ${className}`} title={title} aria-expanded={open} onClick={() => setOpen(!open)}>
        {label}
      </button>
      {open && <div className="twin-version-pop" role="dialog" aria-label={title}>{children}</div>}
    </span>
  )
}

function VersionEntry({ entry, current = false }) {
  return (
    <li className={current ? 'current' : ''}>
      <div className="twin-version-row">
        <strong>v{entry.version}</strong>
        <span>{when(entry.date)}</span>
        {entry.commit && <code title="git commit when this version was registered">{entry.commit}</code>}
      </div>
      <div className="twin-version-changed">
        {entry.changed?.length ? `Changed: ${entry.changed.join(', ')}` : entry.notes || 'No file list'}
      </div>
    </li>
  )
}

const versionsRequest = async (body) => {
  const options = body ? { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json', 'X-Twin-Editor': '1' } } : {}
  const response = await fetch('/api/twin/versions', options)
  let data
  try { data = await response.json() } catch { data = null }
  if (!data?.ok) throw new Error(data?.error || `The versions request failed (${response.status}). Restart the app if it was open during the update.`)
  return data
}

// Saved versions of the twin code (git commits of twin/): save the code as it is now, or bring an older one back.
// Restoring adds a version on top, so nothing is deleted.
function SavedVersions() {
  const [state, setState] = useState(null)     // { git, reason, changed, history }
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')         // '' | 'save' | id being restored
  const [asked, setAsked] = useState('')       // id waiting for the second click
  const [message, setMessage] = useState(null) // { error, text, reload }

  const act = async (body, label) => {
    setBusy(label)
    setMessage(null)
    try {
      const data = await versionsRequest(body)
      setState(data)
      if (body?.action === 'save') { setText(''); setMessage({ text: data.note || `Saved as version ${data.saved}.` }) }
      if (body?.action === 'restore') {
        setMessage(data.restored ? { text: `The twin code is back to ${body.id}, saved as version ${data.restored}.`, reload: true } : { text: data.note })
        fetchTwinVersion()
      }
    } catch (e) {
      setMessage({ error: true, text: e.message })
    } finally {
      setBusy('')
      setAsked('')
    }
  }
  useEffect(() => { act(null, 'read') }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  if (!state) return message ? <p className="twin-version-note error">{message.text}</p> : null
  if (!state.git) return <p className="twin-version-note">Saved versions are off: {state.reason}.</p>
  const pending = state.changed.length
  return (
    <>
      <p className="twin-version-sub">Saved versions of the code</p>
      <p className="twin-version-note" title={state.changed.join(', ')}>
        {state.fresh ? 'This project has no saved versions yet: the first one keeps the whole folder.' : pending ? `${pending} file${pending === 1 ? '' : 's'} changed since the last saved version.` : 'No changes since the last saved version.'}
      </p>
      <form className="twin-version-save" onSubmit={(event) => { event.preventDefault(); if (text.trim()) act({ action: 'save', message: text }, 'save') }}>
        <input className="field-input" value={text} onChange={(event) => setText(event.target.value)} placeholder="What changed" aria-label="What changed"
          disabled={!pending || busy !== ''} maxLength={120} />
        <button type="submit" className="playback-pill" disabled={!pending || !text.trim() || busy !== ''}>{busy === 'save' ? 'Saving…' : 'Save version'}</button>
      </form>
      {message && (
        <p className={`twin-version-note${message.error ? ' error' : ''}`} role="status">
          {message.text}{message.reload && <> <button type="button" className="playback-pill" onClick={() => window.location.reload()}>Reload the app</button></>}
        </p>
      )}
      <ol className="twin-version-list">
        {state.history.map((entry, i) => (
          <li key={entry.id}>
            <div className="twin-version-row">
              <code>{entry.id}</code>
              <span>{entry.date}</span>
              {i > 0 && (
                <button type="button" className="playback-pill twin-version-restore" disabled={busy !== '' || pending > 0}
                  title={pending ? 'Save the current changes first, so nothing is lost' : 'Bring this code back as a new version; later versions stay in the list'}
                  onClick={() => (asked === entry.id ? act({ action: 'restore', id: entry.id }, entry.id) : setAsked(entry.id))}>
                  {busy === entry.id ? 'Restoring…' : asked === entry.id ? 'Confirm restore' : 'Restore'}
                </button>
              )}
            </div>
            <div className="twin-version-changed">{entry.message}</div>
          </li>
        ))}
      </ol>
    </>
  )
}

// Version of the twin model the code has now (Digital Twin bottom bar, next to Run twin; Settings)
export function TwinVersionBadge({ up = false }) {
  const { version, history, error } = useTwinVersion()
  if (!version) return error ? <span className="twin-version-pill muted" title={error}>v?</span> : null
  return (
    <BadgePopover label={`v${version}`} title="Twin model version and its history" up={up}>
      <p className="twin-version-head">Twin model <strong>v{version}</strong></p>
      <p className="twin-version-note">A new version is registered automatically when the twin code (twin/, except charts) changes. History in twin/versions.json.</p>
      <ol className="twin-version-list">
        {history.map((entry, i) => <VersionEntry key={entry.version} entry={entry} current={i === 0} />)}
      </ol>
      <SavedVersions />
    </BadgePopover>
  )
}

// Which twin a recorded run has (App bottom bar, next to Play): version, run type and the twin measurements in the file
export function RunTwinBadge({ info, up = false }) {
  const { history } = useTwinVersion()
  if (!info) return <span className="twin-version-pill muted" title="This session has no digital twin data">device only</span>
  const label = info.version ? `twin ${info.version}` : 'twin · unversioned'
  const entry = info.version ? findVersion(history, info.version) : null
  const run = info.run === 'alone' ? 'Twin alone (simulation)' : info.run === 'shadow' ? 'FrED + twin (shadow)' : 'Twin'
  return (
    <BadgePopover label={label} title="Digital twin of this run" className={info.version ? '' : 'muted'} up={up}>
      <p className="twin-version-head">{run} · <strong>{info.version || 'unversioned'}</strong></p>
      {!info.version && <p className="twin-version-note">Recorded before twin versions were tracked.</p>}
      {entry && <ol className="twin-version-list"><VersionEntry entry={entry} /></ol>}
      {info.version && !entry && history.length > 0 && <p className="twin-version-note">This version is not in this computer's twin/versions.json.</p>}
      <p className="twin-version-sub">Twin measurements in this run</p>
      {info.measurements.length
        ? <ul className="twin-version-measures">{info.measurements.map((name) => <li key={name}>{name}</li>)}</ul>
        : <p className="twin-version-note">None detected.</p>}
    </BadgePopover>
  )
}
