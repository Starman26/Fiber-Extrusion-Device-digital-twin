import { useEffect, useState } from 'react'
import { useTwinVersion } from '../twinVersion.js'
import { TwinVersionBadge } from './TwinVersion.jsx'
import { ConnectionChecks } from './AiView.jsx'
import { DEFAULT_PROJECT_NAME, projectNameSource, saveProjectName, useProjectName } from '../projectName.js'
import { cloud, cloudId, cloudSource, projectIdOf, readDatabase, saveDatabase, testDatabase } from '../experiments.js'

// Panel sizes, folded panels and last tabs the app remembers (not the FrED address)
const LAYOUT_KEYS = [
  'ai-sidebar', 'ai-tab', 'settings-tab', 'playback-variables', 'playback-twin-setup', 'twin-readout',
  'code-editor-width', 'chart-code-width-twin', 'chart-code-width-app', 'twinMapDetailHeight', 'twinMapDetail',
]

const projectRequest = async (body) => {
  const options = body ? { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json', 'X-Twin-Editor': '1' } } : {}
  const response = await fetch('/api/project', options)
  let data
  try { data = await response.json() } catch { data = null }
  if (!data?.ok) throw new Error(data?.error || `The project request failed (${response.status}). Restart the app if it was open during the update.`)
  return data
}

// Name shown in the welcome heading, "Welcome to Digital Twin Modeler @<name>"
// Saved with the project: "name" of its twin.json, or the app's settings for the app's own twin.
function ProjectName({ own }) {
  const saved = useProjectName()
  const [text, setText] = useState(saved ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { setText(saved ?? '') }, [saved])
  const changed = saved !== null && text.trim() !== '' && text.trim() !== saved

  const save = async (name) => {
    setBusy(true)
    setError('')
    try { await saveProjectName(name) } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  return (
    <form className="ai-check project-open" onSubmit={(event) => { event.preventDefault(); if (changed) save(text) }}>
      <div className="ai-check-body">
        <input className="field-input" value={text} onChange={(event) => setText(event.target.value)} disabled={busy || saved === null}
          placeholder={DEFAULT_PROJECT_NAME} aria-label="Project name" />
        <span className={`ai-check-detail${error ? ' project-error' : ''}`} role="status">
          {error || `Shown on the home page as “Welcome to Digital Twin Modeler @${saved ?? '…'}”. ${projectNameSource() === 'database'
            ? `Comes from the connected database (${cloudId}); saving renames it there for everyone.`
            : `Saved ${own ? "in the app's settings" : 'as "name" in the twin.json of this project'}${cloud ? ' and in the connected database' : ''}.`}`}
        </span>
      </div>
      {own && saved !== null && saved !== DEFAULT_PROJECT_NAME && !changed
        ? <button type="button" className="ai-btn" onClick={() => save('')} disabled={busy}>Reset to {DEFAULT_PROJECT_NAME}</button>
        : <button type="submit" className="ai-btn" disabled={busy || !changed}>{busy ? 'Saving…' : 'Save name'}</button>}
    </form>
  )
}

// Folder the app works on: a project made by dtm new (its twin/, charts and versions), or the app's own twin.
// Opening another one reloads the app, so every view reads the new twin.
function ProjectFolder() {
  const [current, setCurrent] = useState(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => { projectRequest().then(setCurrent, (e) => setError(e.message)) }, [])

  const open = async (folder) => {
    setBusy(true)
    setError('')
    try {
      await projectRequest({ path: folder })
      window.location.reload()
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  return (
    <>
      {current && <ProjectName own={current.own} />}
      <div className="ai-check">
        <div className="ai-check-body">
          <span className="ai-check-name">{current ? (current.own ? "The app's own twin" : current.name) : 'Reading…'}</span>
          <span className="ai-check-detail" title={current?.path}>
            {current ? (current.own ? `twin/ of ${current.path}` : current.path) : ''}
          </span>
        </div>
        {current && !current.own && (
          <button type="button" className="ai-btn" onClick={() => open('')} disabled={busy}>Use the app's own twin</button>
        )}
      </div>
      <form className="ai-check project-open" onSubmit={(event) => { event.preventDefault(); if (text.trim()) open(text) }}>
        <div className="ai-check-body">
          <input className="field-input" value={text} onChange={(event) => setText(event.target.value)} disabled={busy}
            placeholder="Folder of a project made with dtm new, e.g. D:\twins\my-twin" aria-label="Project folder" />
          <span className={`ai-check-detail${error ? ' project-error' : ''}`} role="status">
            {error || 'The twin, its charts and its saved versions come from that folder. Runs stay with the app.'}
          </span>
        </div>
        <button type="submit" className="ai-btn" disabled={busy || !text.trim()}>{busy ? 'Opening…' : 'Open project'}</button>
      </form>
    </>
  )
}

// Database of the open project (Supabase): paste the project id and the publishable key of an existing project.
// Saved per project; the app reloads so every view (library, uploads, fault table, Python helpers) uses it.
function ProjectDatabase() {
  const [saved, setSaved] = useState(undefined)
  const [project, setProject] = useState('')
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const [contents, setContents] = useState(null)
  const projectName = useProjectName()

  // What the connected database brings: its sessions (experiments) and the project name declared there
  useEffect(() => {
    if (!cloud) return
    cloud.from('experiments').select('id', { count: 'exact', head: true })
      .then(({ count, error: problem }) => setContents(problem ? { sessions: null } : { sessions: count ?? 0 }))
  }, [])

  useEffect(() => {
    readDatabase().then((data) => {
      setSaved(data || { url: '', key: '' })
      if (data?.url) { setProject(projectIdOf(data.url)); setKey(data.key) }
    })
  }, [])

  const connect = async () => {
    setError('')
    const id = project.trim()
    const url = /^[a-z0-9]{10,40}$/i.test(id) ? `https://${id.toLowerCase()}.supabase.co` : id.replace(/\/+$/, '')
    try { new URL(url) } catch { setError('Give the project id (Supabase → Project Settings → General) or its URL'); return }
    setBusy('Testing…')
    const problem = await testDatabase(url, key.trim()).catch((e) => e.message || String(e))
    if (problem && !/experiments/i.test(problem)) {
      // A missing experiments table still connects (the project is reachable); a bad key or address does not
      setError(`Could not reach the database: ${problem}`)
      setBusy('')
      return
    }
    setBusy('Saving…')
    try {
      await saveDatabase({ project: id, key: key.trim() })
      window.location.reload()
    } catch (e) {
      setError(e.message)
      setBusy('')
    }
  }

  const disconnect = async () => {
    setError('')
    setBusy('Saving…')
    try {
      await saveDatabase({})
      window.location.reload()
    } catch (e) {
      setError(e.message)
      setBusy('')
    }
  }

  const named = projectNameSource() === 'database' ? ` Project “${projectName}”.` : ''
  const brings = contents
    ? `${named}${contents.sessions === null ? ' Its experiments table is not reachable.' : ` ${contents.sessions} saved session${contents.sessions === 1 ? '' : 's'}.`}`
    : named
  const status = saved === undefined
    ? 'Reading…'
    : cloudSource === 'settings'
      ? `Connected to ${cloudId}, saved for this project.${brings}`
      : cloudSource === 'env'
        ? `Using ${cloudId} from apps/gui/.env.local.${brings} Save a database here to use another one for this project.`
        : 'No database: sessions are opened from CSV files only.'

  return (
    <>
      <div className="ai-check">
        <div className="ai-check-body">
          <span className="ai-check-name">Supabase</span>
          <span className="ai-check-detail">{status}</span>
        </div>
        {cloudSource === 'settings' && (
          <button type="button" className="ai-btn" onClick={disconnect} disabled={!!busy}>Disconnect</button>
        )}
      </div>
      <form className="ai-check project-open" onSubmit={(event) => { event.preventDefault(); if (project.trim() && key.trim()) connect() }}>
        <div className="ai-check-body">
          <input className="field-input" value={project} onChange={(event) => setProject(event.target.value)} disabled={!!busy}
            placeholder="Project id, e.g. abcdefghijklmnopqrst (or https://….supabase.co)" aria-label="Supabase project id" />
          <input className="field-input" value={key} onChange={(event) => setKey(event.target.value)} disabled={!!busy}
            placeholder="Publishable key, sb_publishable_…" aria-label="Supabase publishable key" spellCheck={false} />
          <span className={`ai-check-detail${error ? ' project-error' : ''}`} role="status">
            {error || 'Both are in Supabase → Project Settings (General for the id, API Keys for the key). The project needs the experiments table and storage bucket; its past sessions, fault table and project name (supabase/project.sql) load on connect.'}
          </span>
        </div>
        <button type="submit" className="ai-btn" disabled={!!busy || !project.trim() || !key.trim()}>{busy || 'Connect'}</button>
      </form>
    </>
  )
}

const TABS = [
  { id: 'external', label: 'External Connections' },
  { id: 'project', label: 'Project Settings' },
  { id: 'internal', label: 'Internal Settings' },
]
const TAB_KEY = 'settings-tab'

export default function SettingsView() {
  const { version, history, error } = useTwinVersion()
  const [done, setDone] = useState(false)
  const [tab, setTab] = useState(() => {
    try { const saved = localStorage.getItem(TAB_KEY); return TABS.some((item) => item.id === saved) ? saved : 'external' } catch { return 'external' }
  })
  const pickTab = (next) => {
    setTab(next)
    try { localStorage.setItem(TAB_KEY, next) } catch { /* private mode */ }
  }

  const resetLayout = () => {
    for (const key of LAYOUT_KEYS) {
      try { localStorage.removeItem(key) } catch { /* private mode */ }
    }
    setDone(true)
  }

  return (
    <div className="ai-page">
      <div className="view-tabbar shaded unified">
        <h1 className="twin-map-title">Settings</h1>
        <span className="view-tabs" role="tablist" aria-label="Settings view">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              className={tab === item.id ? 'on' : ''}
              onClick={() => pickTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </span>
      </div>
      <div className="ai-view">
        <div className="ai-column">
          {tab === 'external' && (
          <section className="ai-section">
            <h2 className="ai-heading">Connection</h2>
            <ConnectionChecks />
          </section>
          )}
          {tab === 'project' && (<>
          <section className="ai-section">
            <h2 className="ai-heading">Project</h2>
            <ProjectFolder />
          </section>
          <section className="ai-section">
            <h2 className="ai-heading">Database</h2>
            <ProjectDatabase />
          </section>
          <section className="ai-section">
            <h2 className="ai-heading">Twin model</h2>
            <div className="ai-check">
              <div className="ai-check-body">
                <span className="ai-check-name">Version {version ? <TwinVersionBadge /> : null}</span>
                <span className="ai-check-detail">
                  {version
                    ? `${history.length} version${history.length === 1 ? '' : 's'} registered in twin/versions.json. A new one is added when the twin code changes.`
                    : error || 'Reading…'}
                </span>
              </div>
            </div>
          </section>
          </>)}
          {tab === 'internal' && (
          <section className="ai-section">
            <h2 className="ai-heading">Layout</h2>
            <div className="ai-check">
              <div className="ai-check-body">
                <span className="ai-check-name">Panel sizes and hidden panels</span>
                <span className="ai-check-detail">
                  {done
                    ? 'Reset. Restart the app (or reload the window) to see the default layout.'
                    : 'Code editor widths, folded sidebars and panels, hidden variable rows and the last tabs opened.'}
                </span>
              </div>
              <button type="button" className="ai-btn" onClick={resetLayout} disabled={done}>Reset layout</button>
            </div>
          </section>
          )}
        </div>
      </div>
    </div>
  )
}
