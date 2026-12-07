import { useCallback, useEffect, useState } from 'react'
import { postJson, refreshSession, useOrionSession } from '../orionSession.js'
import NewExperimentForm from './NewExperimentForm.jsx'
import Workflows from './Workflows.jsx'

function formatWhen(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

const STATUS_ICONS = {
  // check in a circle
  ok: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM5.4 8.1l1.8 1.8 3.4-3.6',
  // device with a slash: nothing connected
  warn: 'M3 4h10v6.5H3zM6 13h4M8 10.5V13M2.5 2.5l11 11',
  // cross in a circle
  bad: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM6 6l4 4M10 6l-4 4',
  // clock
  wait: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM8 4.8V8l2.2 1.4',
  // dash in a circle
  idle: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM5.5 8h5',
}

function Status({ state, label }) {
  return (
    <span className={`ai-status ${state}`}>
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d={STATUS_ICONS[state] || STATUS_ICONS.idle} fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {label}
    </span>
  )
}

// MCP account, MCP server and GitHub repo checks (shown in Settings)
export function ConnectionChecks() {
  const session = useOrionSession()
  return (
    <>
      <SessionCheck session={session} />
      <McpCheck signedIn={session.signed_in} />
      <RepoCheck />
    </>
  )
}

function SessionCheck({ session }) {
  const state = session.loading ? 'wait' : session.signed_in ? 'ok' : 'bad'
  const label = session.loading ? 'Checking' : session.signed_in ? 'Signed in' : session.expired ? 'Expired' : 'Signed out'
  return (
    <div className="ai-check">
      <div className="ai-check-body">
        <span className="ai-check-name">MCP Account <Status state={state} label={label} /></span>
        <span className="ai-check-detail">
          {session.loading && 'Checking…'}
          {!session.loading && session.signed_in && [session.email, session.team].filter(Boolean).join(' · ')}
          {!session.loading && !session.signed_in && (session.expired ? 'Session expired: use Sign in for MCP at the top left.' : 'Not signed in: use Sign in for MCP at the top left.')}
        </span>
      </div>
      <button type="button" className="ai-btn" onClick={() => refreshSession()}>Refresh</button>
    </div>
  )
}

function McpCheck({ signedIn }) {
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  const run = useCallback(async () => {
    setBusy(true)
    try {
      const res = await fetch('/api/ai/mcp')
      setResult(await res.json())
    } catch (error) {
      setResult({ ok: false, state: 'error', error: error.message })
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => { if (signedIn) run() }, [signedIn, run])

  const state = busy ? 'wait' : !result ? 'idle' : result.state === 'ok' ? 'ok' : result.state === 'warn' ? 'warn' : 'bad'
  let detail = 'Not checked yet.'
  if (busy) detail = 'Starting the MCP…'
  else if (result?.state === 'ok') detail = `${result.devices.length} device${result.devices.length === 1 ? '' : 's'} reachable · tools: ${result.tools.join(', ')}`
  else if (result?.state === 'warn') detail = `MCP answers (${result.tools.join(', ')}), but the account says: ${result.problems.join(' ')}`
  else if (result) detail = result.error || 'The MCP did not start.'
  const noDevices = result?.state === 'warn' && result.problems.some((text) => /no devices/i.test(text))
  const label = busy ? 'Checking' : !result ? 'Not checked' : result.state === 'ok' ? 'Connected' : noDevices ? 'No devices' : result.state === 'warn' ? 'Limited' : 'Error'

  return (
    <div className="ai-check">
      <div className="ai-check-body">
        <span className="ai-check-name">MCP server <Status state={state} label={label} /></span>
        <span className="ai-check-detail">{detail}</span>
        {result?.devices?.length > 0 && (
          <ul className="ai-devices">
            {result.devices.map((line) => <li key={line}>{line}</li>)}
          </ul>
        )}
      </div>
      <button type="button" className="ai-btn" disabled={busy} onClick={run}>{busy ? 'Checking…' : 'Check'}</button>
    </div>
  )
}

function RepoCheck() {
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  const run = useCallback(async () => {
    setBusy(true)
    try {
      const res = await fetch('/api/ai/repo')
      setResult(await res.json())
    } catch (error) {
      setResult({ ok: false, state: 'error', error: error.message })
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => { run() }, [run])

  const state = busy ? 'wait' : !result ? 'idle' : result.state === 'ok' ? 'ok' : result.state === 'warn' ? 'warn' : 'bad'
  const label = busy ? 'Checking' : !result ? 'Not checked' : result.state === 'ok' ? 'Connected' : result.state === 'warn' ? 'Offline' : 'Error'
  let detail = 'Not checked yet.'
  if (busy) detail = 'Checking the repository…'
  else if (result?.repo) {
    const sync = [
      result.ahead > 0 && `${result.ahead} to push`,
      result.behind > 0 && `${result.behind} to pull`,
      result.changes > 0 && `${result.changes} local change${result.changes === 1 ? '' : 's'}`,
    ].filter(Boolean).join(', ') || 'up to date'
    detail = [result.repo, result.branch, result.commit, sync].filter(Boolean).join(' · ')
    if (result.state === 'warn') detail += ` · GitHub not reachable: ${result.error}`
  } else if (result) detail = result.error || 'Could not read the repository.'

  return (
    <div className="ai-check">
      <div className="ai-check-body">
        <span className="ai-check-name">
          <svg className="ai-github" viewBox="0 0 16 16" aria-hidden="true">
            <path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z" />
          </svg>
          GitHub Repo <Status state={state} label={label} /></span>
        <span className="ai-check-detail">{detail}</span>
      </div>
      <button type="button" className="ai-btn" disabled={busy} onClick={run}>{busy ? 'Checking…' : 'Check'}</button>
    </div>
  )
}

function ProviderRow({ provider, onChange }) {
  const [editing, setEditing] = useState(false)
  const [key, setKey] = useState('')
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')

  const act = async (action, extra) => {
    setBusy(action)
    setMessage('')
    const data = await postJson('/api/ai/keys', { provider: provider.id, action, ...extra })
    setBusy('')
    if (!data.ok) { setMessage(data.error || 'Failed.'); return }
    onChange(data.providers)
    if (action === 'set') { setKey(''); setUrl(''); setEditing(false) }
  }

  const test = provider.test
  const state = !provider.loaded ? 'idle' : test?.ok === true ? 'ok' : test?.ok === false ? 'bad' : test ? 'warn' : 'loaded'
  const label = { idle: provider.needs_url ? 'Not set' : 'No key', loaded: 'Not tested', ok: 'Valid', bad: 'Invalid', warn: 'Unverified' }[state]
  let detail = provider.needs_url ? 'No server set.' : 'No key saved.'
  if (provider.loaded) {
    const what = provider.needs_url
      ? `${provider.base_url}${provider.has_key ? ` · key ${provider.hint}` : ''}`
      : `Key ${provider.hint || ''}`
    detail = `${what} · saved ${formatWhen(provider.saved_at)}`
    if (test) detail += ` · ${test.message}`
    else detail += ' · not tested'
  }
  const canSave = provider.needs_url ? /^https?:\/\//.test(url.trim()) : Boolean(key.trim())

  return (
    <div className="ai-provider">
      <div className="ai-check-body">
        <span className="ai-check-name">{provider.label} {provider.models !== provider.label && <span className="ai-muted">{provider.models}</span>} <Status state={state} label={label} /></span>
        <span className="ai-check-detail">{detail}</span>
        {editing && (
          <form className="ai-key-form" onSubmit={(event) => { event.preventDefault(); act('set', { key, base_url: url }) }}>
            {provider.needs_url && (
              <input
                className="ai-input"
                type="url"
                spellCheck={false}
                value={url}
                placeholder="http://localhost:8000/v1"
                aria-label="Server URL"
                autoFocus
                onChange={(event) => setUrl(event.target.value)}
              />
            )}
            <input
              className="ai-input"
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={key}
              placeholder={provider.key_optional ? 'API key (optional)' : `${provider.label} API key`}
              aria-label={`${provider.label} API key`}
              autoFocus={!provider.needs_url}
              onChange={(event) => setKey(event.target.value)}
            />
            <button type="submit" className="ai-btn primary" disabled={!canSave || busy === 'set'}>{busy === 'set' ? 'Saving…' : 'Save'}</button>
            <button type="button" className="ai-btn" onClick={() => { setEditing(false); setKey(''); setUrl('') }}>Cancel</button>
          </form>
        )}
        {message && <span className="ai-check-detail ai-error">{message}</span>}
      </div>
      {!editing && (
        <div className="ai-row-actions">
          {provider.loaded && <button type="button" className="ai-btn" disabled={Boolean(busy)} onClick={() => act('test')}>{busy === 'test' ? 'Testing…' : 'Test'}</button>}
          <button type="button" className="ai-btn" disabled={Boolean(busy)} onClick={() => setEditing(true)}>{provider.loaded ? 'Replace' : provider.needs_url ? 'Set up' : 'Add key'}</button>
          {provider.loaded && <button type="button" className="ai-btn" disabled={Boolean(busy)} onClick={() => act('clear')}>Remove</button>}
        </div>
      )}
    </div>
  )
}

function summarize(definition) {
  if (!definition) return ''
  const models = definition.agents?.models?.length || 0
  const arms = (definition.arms || []).join('')
  const totals = definition.totals || {}
  const exec = definition.execution || {}
  return [
    `${models} model${models === 1 ? '' : 's'}`,
    arms && `conditions ${arms}`,
    definition.faults?.scenarios?.length && definition.faults.scenarios.join(', '),
    exec.repetitions && `${exec.repetitions} reps`,
    definition.protocol?.duration_min && `${definition.protocol.duration_min} min`,
    totals.runs && `${totals.runs} runs`,
    exec.plant === 'real' ? 'real FrED' : exec.plant === 'sim' ? 'simulated' : '',
    exec.devices?.length && exec.devices.join(', '),
  ].filter(Boolean).join(' · ')
}

const PROVIDER_GROUPS = [
  { id: 'closed', label: 'Closed models' },
  { id: 'open', label: 'Open-weight models' },
  { id: 'local', label: 'On-premise' },
]

const SIDE_KEY = 'ai-sidebar'
const TAB_KEY = 'ai-tab'

const TABS = [
  { id: 'experiments', label: 'Experiments' },
  { id: 'workflows', label: 'Workflows' },
  { id: 'ml', label: 'ML' },
  { id: 'results', label: 'Results' },
]

function Chevron({ back }) {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true">
      <path d={back ? 'M10 3.5 5.5 8l4.5 4.5' : 'M6 3.5 10.5 8 6 12.5'} fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export default function AiView() {
  const session = useOrionSession()
  const [sideOpen, setSideOpen] = useState(() => { try { return localStorage.getItem(SIDE_KEY) !== 'collapsed' } catch { return true } })
  const toggleSide = () => {
    const next = !sideOpen
    setSideOpen(next)
    try { localStorage.setItem(SIDE_KEY, next ? 'open' : 'collapsed') } catch { /* private mode */ }
  }
  const [providers, setProviders] = useState(null)
  const [experiments, setExperiments] = useState(null)
  const [creating, setCreating] = useState(false)
  const [tab, setTab] = useState(() => {
    try { const saved = localStorage.getItem(TAB_KEY); return TABS.some((item) => item.id === saved) ? saved : 'experiments' } catch { return 'experiments' }
  })
  const pickTab = (next) => {
    setTab(next)
    try { localStorage.setItem(TAB_KEY, next) } catch { /* private mode */ }
  }

  useEffect(() => {
    fetch('/api/ai/keys').then((res) => res.json()).then((data) => setProviders(data.providers || [])).catch(() => setProviders([]))
    fetch('/api/ai/experiments').then((res) => res.json()).then((data) => setExperiments(data.experiments || [])).catch(() => setExperiments([]))
  }, [])

  const loaded = (providers || []).filter((item) => item.loaded).length
  // Experiments can be defined at any time; this only says what is still missing to run them
  const missing = [!session.signed_in && 'sign in for MCP', providers && loaded === 0 && 'add an AI API key'].filter(Boolean)
  const pending = missing.length ? `You can define experiments now. To run them later, ${missing.join(' and ')}.` : ''

  return (
   <div className="ai-page">
    <div className="view-tabbar shaded unified">
      <h1 className="twin-map-title">AI Lab <span>&amp; Experiments</span></h1>
      <span className="view-tabs" role="tablist" aria-label="AI view">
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
    <div className="ai-view ai-split">
      <aside className={`ai-side${sideOpen ? '' : ' collapsed'}`} aria-label="AI providers">
        {!sideOpen && (
          <button type="button" className="ai-rail" aria-expanded={false} aria-label="Expand sidebar" title="Expand sidebar" onClick={toggleSide}>
            <Chevron />
            <span>AI providers</span>
          </button>
        )}
        <section className="ai-section">
          <div className="ai-heading-row">
            <h2 className="ai-heading">AI providers <span className="ai-muted">{providers ? `${loaded} of ${providers.length} loaded` : ''}</span></h2>
            <button type="button" className="ai-fold" aria-expanded={true} aria-label="Collapse sidebar" title="Collapse sidebar" onClick={toggleSide}>
              <Chevron back />
            </button>
          </div>
          {providers === null && <p className="ai-check-detail">Loading…</p>}
          {providers && PROVIDER_GROUPS.map((group) => {
            const rows = providers.filter((provider) => provider.group === group.id)
            if (!rows.length) return null
            return (
              <div key={group.id} className="ai-provider-group">
                <h3 className="ai-subheading">{group.label}</h3>
                {rows.map((provider) => <ProviderRow key={provider.id} provider={provider} onChange={setProviders} />)}
              </div>
            )
          })}
          <p className="ai-note">Keys are encrypted for your Windows user on this computer and only sent to their own provider.</p>
        </section>
      </aside>

      <div className="ai-main">
       <div className={`ai-column${tab === 'workflows' ? ' wide' : ''}`}>
        {tab === 'experiments' && (
        <section className="ai-section">
          <div className="ai-heading-row">
            <h2 className="ai-heading">Experiments</h2>
            {!creating && (
              <button type="button" className="ai-btn primary" onClick={() => setCreating(true)}>
                New experiment
              </button>
            )}
          </div>
          {pending && <p className="ai-note">{pending}</p>}
          {creating && (
            <NewExperimentForm
              providers={providers}
              onCancel={() => setCreating(false)}
              onCreated={(experiment) => { setExperiments((rows) => [experiment, ...(rows || [])]); setCreating(false) }}
            />
          )}
          {experiments?.length === 0 && !creating && <p className="ai-check-detail">No experiments yet.</p>}
          {experiments?.map((row) => (
            <div key={row.id} className="ai-experiment">
              <span className="ai-check-name">{row.name}</span>
              <span className="ai-check-detail">{[formatWhen(row.created_at), row.status].filter(Boolean).join(' · ')}</span>
              {row.description && <span className="ai-check-detail">{row.description}</span>}
              {row.definition && <span className="ai-check-detail">{summarize(row.definition)}</span>}
            </div>
          ))}
        </section>
        )}
        {tab === 'workflows' && <Workflows providers={providers} />}
        {tab === 'ml' && (
          <section className="ai-section">
            <h2 className="ai-heading">ML</h2>
            <p className="ai-check-detail">Nothing here yet.</p>
          </section>
        )}
        {tab === 'results' && (
          <section className="ai-section">
            <h2 className="ai-heading">Results</h2>
            <p className="ai-check-detail">No results yet.</p>
          </section>
        )}
       </div>
      </div>
    </div>
   </div>
  )
}
