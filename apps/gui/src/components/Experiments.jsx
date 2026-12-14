import { useEffect, useRef, useState } from 'react'
import { cloud, cloudId, downloadExperiment, listExperiments, renameExperiment } from '../experiments.js'
import { useProjectName } from '../projectName.js'

function formatWhen(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function formatSpan(seconds) {
  if (!Number.isFinite(seconds)) return ''
  if (seconds >= 60) return `${(seconds / 60).toFixed(1)} min`
  return `${seconds.toFixed(0)} s`
}

// Quick actions under the welcome heading
const QUICK_ACTIONS = [
  {
    id: 'twin',
    label: 'Start Digital Twin',
    icon: <path d="M5 3.5v9l7-4.5z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />,
  },
  {
    id: 'failure',
    label: 'Start failure test',
    icon: <path d="M8 2.5 14 13H2zM8 6.5v3M8 11.2v.1" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />,
  },
  {
    id: 'mcp',
    label: 'Set the MCP',
    icon: <path d="M6.5 9.5 9.5 6.5M7 4.5l1.3-1.3a2.5 2.5 0 0 1 3.5 3.5L10.5 8M9 11.5l-1.3 1.3a2.5 2.5 0 0 1-3.5-3.5L5.5 8" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />,
  },
]

export function ExperimentLibrary({ onOpen, onAction = () => {} }) {
  const [rows, setRows] = useState(null)
  const [query, setQuery] = useState('')
  const [opening, setOpening] = useState('')
  const [saving, setSaving] = useState('')
  const [message, setMessage] = useState('')
  const [editing, setEditing] = useState(null)
  const [unreachable, setUnreachable] = useState(false)
  const projectName = useProjectName()
  const [repo, setRepo] = useState(undefined)

  // Git repository of the open project (undefined while reading, null without git, '' with no remote)
  useEffect(() => {
    let cancel = false
    fetch('/api/project').then((r) => r.json()).then((data) => { if (!cancel && data?.ok) setRepo(data.repo ?? null) }).catch(() => {})
    return () => { cancel = true }
  }, [])

  useEffect(() => {
    if (!cloud) return undefined
    let cancel = false
    listExperiments()
      .then((next) => { if (!cancel) setRows(next) })
      .catch((error) => { if (!cancel) { setRows([]); setUnreachable(true); setMessage(error.message) } })
    return () => { cancel = true }
  }, [])

  if (!cloud) return null

  const needle = query.trim().toLowerCase()
  const shown = (rows || []).filter((row) => {
    if (!needle) return true
    return [row.name, row.notes, row.filename].some((value) => String(value || '').toLowerCase().includes(needle))
  })

  const openRow = async (row) => {
    setOpening(row.id)
    setMessage('')
    try {
      const text = await downloadExperiment(row.storage_path)
      onOpen(text, row.filename || `${row.name}.csv`, { title: row.name, note: row.notes || '' })
    } catch (error) {
      setMessage(error.message)
    } finally {
      setOpening('')
    }
  }

  const saveRow = async (row) => {
    setSaving(row.id)
    setMessage('')
    try {
      const text = await downloadExperiment(row.storage_path)
      const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }))
      const link = document.createElement('a')
      link.href = url
      link.download = row.filename || `${row.name}.csv`
      document.body.appendChild(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (error) {
      setMessage(error.message)
    } finally {
      setSaving('')
    }
  }

  const commitRename = async () => {
    if (!editing) return
    const { id, value } = editing
    setEditing(null)
    const row = rows?.find((item) => item.id === id)
    const name = value.trim()
    if (!row || !name || name === row.name) return
    setRows((current) => current.map((item) => (item.id === id ? { ...item, name } : item)))
    setMessage('')
    try {
      await renameExperiment(id, name)
    } catch (error) {
      setRows((current) => current.map((item) => (item.id === id ? { ...item, name: row.name } : item)))
      setMessage(error.message)
    }
  }

  const meta = (row) => (
    <span className="playback-library-meta">
      {[formatWhen(row.created_at), formatSpan(row.duration_s), row.filename].filter(Boolean).join(' · ')}
    </span>
  )

  return (
    <div className="playback-library">
      <div className="playback-library-split">
        <div className="playback-welcome-col">
          <h1 className="playback-welcome">Welcome to Digital Twin Modeler <span><i>@{projectName ?? ''}</i></span></h1>
          <div className="quick-actions">
            {QUICK_ACTIONS.map((action) => (
              <button key={action.id} type="button" className="quick-action" onClick={() => onAction(action.id)}>
                <svg viewBox="0 0 16 16" aria-hidden="true">{action.icon}</svg>
                {action.label}
              </button>
            ))}
          </div>
        </div>
        <div className="playback-library-main">
          <label className="playback-search">
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <circle cx="7" cy="7" r="4.2" fill="none" stroke="currentColor" strokeWidth="1.3" />
              <path d="M10.2 10.2 13 13" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
            </svg>
            <input
              value={query}
              placeholder="Search database"
              aria-label="Search database"
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          {message && <p className="playback-library-alert" role="alert">{message}</p>}
          <div className="playback-library-list">
            {rows === null && <p className="playback-library-status">Loading…</p>}
            {rows?.length === 0 && <p className="playback-library-status">No experiments yet.</p>}
            {rows?.length > 0 && shown.length === 0 && <p className="playback-library-status">No matches.</p>}
            {shown.map((row) => (
              <div key={row.id} className={`playback-library-row ${editing?.id === row.id ? 'editing' : ''}`}>
                {editing?.id === row.id ? (
                  <div className="playback-library-item">
                    <input
                      className="playback-library-rename"
                      value={editing.value}
                      aria-label="Experiment name"
                      autoFocus
                      onFocus={(event) => event.target.select()}
                      onChange={(event) => setEditing({ id: row.id, value: event.target.value })}
                      onBlur={commitRename}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') commitRename()
                        if (event.key === 'Escape') setEditing(null)
                      }}
                    />
                    {meta(row)}
                    {row.notes ? <span className="playback-library-note">{row.notes}</span> : null}
                  </div>
                ) : (
                  <button
                    type="button"
                    className="playback-library-item"
                    disabled={opening === row.id}
                    onClick={() => openRow(row)}
                  >
                    <span className="playback-library-name">{row.name}</span>
                    {opening === row.id ? <span className="playback-library-meta">Opening…</span> : meta(row)}
                    {row.notes ? <span className="playback-library-note">{row.notes}</span> : null}
                  </button>
                )}
                <button
                  type="button"
                  className="playback-library-download playback-library-edit"
                  aria-label={`Rename ${row.name}`}
                  title="Rename"
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => setEditing({ id: row.id, value: row.name })}
                >
                  <svg viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M10.6 2.9 13.1 5.4 6 12.5 3 13l.5-3z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
                  </svg>
                </button>
                <button
                  type="button"
                  className="playback-library-download"
                  aria-label={`Download ${row.filename || row.name} as CSV`}
                  title="Download CSV"
                  disabled={saving === row.id}
                  onClick={() => saveRow(row)}
                >
                  <svg viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M8 2.5v7.2M5 6.9 8 9.9l3-3M3 11.5v1.5h10v-1.5" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
      <p className="playback-library-db">
        <span title={`Supabase project ${cloudId}`}>
          {rows === null ? 'Connecting to' : unreachable ? 'Not connected to' : 'Connected to'} <code>{cloudId}</code>
        </span>
        {repo !== undefined && (
          <span title="Git repository of the open project">
            {repo ? <>Repository <code>{repo}</code></> : repo === '' ? 'Local repository, no remote' : 'No git repository'}
          </span>
        )}
      </p>
    </div>
  )
}

export default function Experiments({ onOpen }) {
  const [open, setOpen] = useState(false)
  const [rows, setRows] = useState(null)
  const [opening, setOpening] = useState('')
  const [message, setMessage] = useState('')
  const boxRef = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    let cancel = false
    listExperiments()
      .then((next) => { if (!cancel) setRows(next) })
      .catch((error) => { if (!cancel) { setRows([]); setMessage(error.message) } })
    const close = (event) => {
      if (!boxRef.current?.contains(event.target)) setOpen(false)
    }
    const onKey = (event) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      cancel = true
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  if (!cloud) return null

  const openRow = async (row) => {
    setOpening(row.id)
    setMessage('')
    try {
      const text = await downloadExperiment(row.storage_path)
      onOpen(text, row.filename || `${row.name}.csv`, { title: row.name, note: row.notes || '' })
      setOpen(false)
    } catch (error) {
      setMessage(error.message)
    } finally {
      setOpening('')
    }
  }

  return (
    <div className="playback-experiments" ref={boxRef}>
      <button
        type="button"
        className={`playback-cloud ${open ? 'active' : ''}`}
        aria-label="Experiments"
        title="Experiments"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <svg viewBox="0 0 16 16" aria-hidden="true">
          <path d="M4.4 11.5h7.3a2.15 2.15 0 0 0 .25-4.28 3.05 3.05 0 0 0-5.85-.85 1.95 1.95 0 0 0-1.7 5.13z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div className="playback-experiments-pop">
          <div className="playback-experiments-list">
            {rows === null && <p className="playback-experiments-empty">Loading…</p>}
            {rows?.length === 0 && <p className="playback-experiments-empty">No experiments yet.</p>}
            {rows?.map((row) => (
              <button
                key={row.id}
                type="button"
                className="playback-experiments-item"
                disabled={opening === row.id}
                onClick={() => openRow(row)}
              >
                <span className="playback-experiments-name">{row.name}</span>
                <span className="playback-experiments-meta">
                  {[formatWhen(row.created_at), formatSpan(row.duration_s), row.notes].filter(Boolean).join(' · ')}
                </span>
              </button>
            ))}
          </div>
          {message && <p className="playback-experiments-message">{message}</p>}
        </div>
      )}
    </div>
  )
}
