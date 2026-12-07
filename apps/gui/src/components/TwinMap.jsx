import { useCallback, useEffect, useRef, useState } from 'react'
import CodeEditor from './CodeEditor.jsx'
import { CodeButton } from './TwinCharts.jsx'
import { fetchTwinVersion } from '../twinVersion.js'

const EDITOR_KEY = 'code-editor-width'
const EDITOR_MIN = 320

function savedWidth() {
  try { const n = Number(localStorage.getItem(EDITOR_KEY)); return n >= EDITOR_MIN ? n : null } catch { return null }
}

// Modelation view: variable map of the twin, built by apps/scripts/twin_map.py from the current code.
export default function TwinMap() {
  const [page, setPage] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [editing, setEditing] = useState(false)
  const [editorOpened, setEditorOpened] = useState(false) // stays mounted so unsaved edits survive closing it
  const [editorWidth, setEditorWidth] = useState(savedWidth) // null = default width from CSS
  const [dragging, setDragging] = useState(false)
  const bodyRef = useRef(null)
  const slotRef = useRef(null)

  // Drag the editor's left edge; the map keeps at least 240px
  const startResize = (event) => {
    event.preventDefault()
    const handle = event.currentTarget
    handle.setPointerCapture(event.pointerId)
    const startX = event.clientX
    const startW = slotRef.current?.getBoundingClientRect().width || 600
    const maxW = Math.max(EDITOR_MIN, (bodyRef.current?.clientWidth || 1200) - 240)
    let width = startW
    setDragging(true)
    const move = (e) => {
      width = Math.round(Math.min(maxW, Math.max(EDITOR_MIN, startW + startX - e.clientX)))
      setEditorWidth(width)
    }
    const up = () => {
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', up)
      handle.removeEventListener('pointercancel', up)
      setDragging(false)
      try { localStorage.setItem(EDITOR_KEY, String(width)) } catch { /* private mode */ }
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', up)
    handle.addEventListener('pointercancel', up)
  }

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const response = await fetch('/api/twin/map')
      const text = await response.text()
      const isPage = (response.headers.get('content-type') || '').startsWith('text/html') && text.includes('id="canvas"')
      if (!response.ok || !isPage) {
        let message = `Could not build the map (${response.status}). Restart the app if it was open during the update.`
        try { message = JSON.parse(text).error || message } catch { /* not json */ }
        throw new Error(message)
      }
      setPage(text)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  // The map's header holds the Code editor / Reload buttons: it asks by postMessage, we answer with the state
  const frameRef = useRef(null)
  const toggleEditor = useCallback(() => { setEditorOpened(true); setEditing((open) => !open) }, [])
  const tellFrame = useCallback(() => {
    frameRef.current?.contentWindow?.postMessage({ source: 'twin-app', codeOpen: editing, loading }, '*')
  }, [editing, loading])
  useEffect(() => { tellFrame() }, [tellFrame])
  useEffect(() => {
    const onMessage = (event) => {
      if (event.source !== frameRef.current?.contentWindow || event.data?.source !== 'twin-map') return
      if (event.data.action === 'code') toggleEditor()
      if (event.data.action === 'reload') load()
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [load, toggleEditor])

  return (
    <div className="twin-map">
      {/* No bar of its own: the title, view tabs and these actions share the map's header (one bar per view) */}
      {!page && (
        <div className="view-tabbar shaded unified">
          <h1 className="twin-map-title">Digital Twin <span>&amp; Physical Relations</span></h1>
          <span className="view-tabbar-actions twin-map-actions">
            <CodeButton open={editing} onClick={toggleEditor} title="Edit the twin code (twin/graph.py)" />
            <button type="button" className="code-toggle" onClick={load} disabled={loading}>
              {loading ? 'Building map…' : 'Reload from code'}
            </button>
          </span>
        </div>
      )}
      {error && <p className="refresh-error">{error}</p>}
      <div className={`twin-map-body${dragging ? ' resizing' : ''}`} ref={bodyRef}>
        {page && <iframe ref={frameRef} title="Digital twin variable map" srcDoc={page} onLoad={tellFrame} />}
        {editorOpened && (
          <div
            className="code-editor-slot"
            hidden={!editing}
            ref={slotRef}
            style={editorWidth ? { flexBasis: `${editorWidth}px` } : undefined}
          >
            <div
              className="code-editor-resize"
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize code editor"
              title="Drag to resize · double-click to reset"
              onPointerDown={startResize}
              onDoubleClick={() => { setEditorWidth(null); try { localStorage.removeItem(EDITOR_KEY) } catch { /* private mode */ } }}
            />
            <CodeEditor onSaved={() => { load(); fetchTwinVersion() }} onClose={() => setEditing(false)} />
          </div>
        )}
      </div>
    </div>
  )
}
