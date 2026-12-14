import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/inter/400.css'
import '@fontsource/inter/600.css'
import '@fontsource/raleway/400.css'
import '@fontsource/raleway/400-italic.css'
import '@fontsource/raleway/500.css'
import '@fontsource/raleway/600.css'
import '@fontsource/raleway/700.css'
import CrashScreen from './components/CrashScreen.jsx'
import Spectator from './components/Spectator.jsx'
import './index.css'
import { connectCloud } from './experiments.js'
import { watchCode } from './share.js'

// The hosted viewer page (viewer.html, built by vite.viewer.config.js, published by .github/workflows/viewer-pages.yml):
// only the view of a shared session, without the app around it. There is no local API here, so the database is the
// one of the build (VITE_SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY).

// Opened without ?s=CODE: ask for the code
function CodeEntry() {
  const [code, setCode] = useState('')
  const clean = code.trim().toUpperCase()
  const ok = /^[A-Z0-9]{4,12}$/.test(clean)
  const go = (event) => {
    event.preventDefault()
    if (ok) window.location.search = `?s=${clean}`
  }
  return (
    <div className="playback">
      <main className="screen playback-stage">
        <form className="playback-empty watch-join" onSubmit={go}>
          <h1 className="playback-welcome">Digital Twin Modeler</h1>
          <p>Type the code of the session the host shared with you.</p>
          <div className="watch-join-row">
            <input className="field-input" value={code} maxLength={12} autoFocus placeholder="Session code" aria-label="Session code" onChange={(e) => setCode(e.target.value)} />
            <button type="submit" className="playback-pill active" disabled={!ok}>Continue</button>
          </div>
        </form>
      </main>
    </div>
  )
}

const code = watchCode()

connectCloud().finally(() => {
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <CrashScreen>
        <div className="app">
          <div className="workspace">
            {code ? <Spectator code={code} /> : <CodeEntry />}
          </div>
        </div>
      </CrashScreen>
    </StrictMode>
  )
})
