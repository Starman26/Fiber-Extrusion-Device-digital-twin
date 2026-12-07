import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { chartAt } from '../chartFocus.js'
import { BLOCKS, indented, matches, refAt, resolve, sessionSymbols, unresolved } from '../codeRefs.js'

// Python highlighter with VS Code "Light+" colors (see .code-* in index.css).
// Order matters: strings and comments first so nothing inside them is colored.
const BUILTINS = 'abs|all|any|bool|callable|dict|enumerate|filter|float|getattr|hasattr|int|isinstance|issubclass|iter|len|list|map|max|min|next|object|open|print|range|repr|reversed|round|set|setattr|sorted|str|sum|super|tuple|type|zip'
const TOKEN = new RegExp([
  /((?:\b[rRbBfFuU]{1,2})?(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?))/.source, // 1 string
  /(#[^\n]*)/.source, // 2 comment
  /(@(?:physical|twin|sync|signal|session)\.[\w.]*)/.source, // 3 reference to a column or graph name (codeRefs.js)
  /(@[A-Za-z_][\w.]*)/.source, // 4 decorator
  /\b(def|class)(\s+)([A-Za-z_]\w*)/.source, // 5 keyword, 6 space, 7 name
  /\b(if|elif|else|for|while|break|continue|return|yield|try|except|finally|raise|with|import|from|as|pass|assert|await|async)\b/.source, // 8 control flow
  /\b(and|or|not|in|is|lambda|del|global|nonlocal|None|True|False)\b/.source, // 9 other keywords and constants
  /\b(self|cls)\b/.source, // 10
  `\\b(${BUILTINS})(?=\\s*\\()`, // 11 builtin call
  /\b([A-Za-z_]\w*)(?=\s*\()/.source, // 12 function call
  /\b([A-Z][A-Za-z0-9]*[a-z]\w*)\b/.source, // 13 CapWords: class names
  /\b(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\b/.source, // 14 number
].join('|'), 'g')
const KIND = {
  1: 'code-string', 2: 'code-comment', 3: 'code-ref', 4: 'code-decorator', 8: 'code-control', 9: 'code-keyword',
  10: 'code-self', 11: 'code-function', 12: 'code-function', 13: 'code-class', 14: 'code-number',
}

function highlight(text) {
  const parts = []
  let last = 0
  for (const match of text.matchAll(TOKEN)) {
    if (match.index > last) parts.push(text.slice(last, match.index))
    const k = match.index
    if (match[5]) {
      parts.push(<span key={k} className="code-keyword">{match[5]}</span>, match[6],
        <span key={`${k}n`} className={match[5] === 'def' ? 'code-function' : 'code-class'}>{match[7]}</span>)
    } else {
      const group = match.findIndex((value, i) => i > 0 && value !== undefined)
      // a CapWords call is a constructor: color it as a class
      const kind = group === 12 && /^[A-Z][a-z]/.test(match[0]) ? 'code-class' : KIND[group]
      parts.push(<span key={k} className={kind}>{match[0]}</span>)
    }
    last = match.index + match[0].length
  }
  parts.push(text.slice(last))
  return parts
}

const FILE_NAMES = { graph: 'twin/graph.py', charts: 'twin/charts/twin_panel.py', charts_app: 'twin/charts/app_panel.py' }

const request = async (file, options = {}) => {
  const response = await fetch(`/api/twin/code?file=${file}`, { ...options, headers: { 'Content-Type': 'application/json', 'X-Twin-Editor': '1' } })
  let body
  try { body = await response.json() } catch { body = null }
  if (!body?.ok) throw new Error(body?.error || `The editor request failed (${response.status}). Restart the app if it was open during the update.`)
  // A server started before the update only knows twin/graph.py and answers with it whatever file is asked
  if (body.name && body.name !== FILE_NAMES[file]) throw new Error(`The app's server is still the old version: it opened ${body.name} instead of ${FILE_NAMES[file]}. Close the app (and the terminal running npm run dev) and start it again.`)
  return body
}

// Names the editor offers after an @ (apps/scripts/twin_symbols.py); an error leaves the menu empty
const fetchSymbols = async (file) => {
  try {
    const response = await fetch(`/api/twin/symbols?file=${file}`)
    const body = await response.json()
    return body?.ok ? body.symbols : []
  } catch {
    return []
  }
}

const LINE_PX = 18
const PAD = { top: 8, left: 10 }

const DRAWER_MIN = 320

// Side panel for a CodeEditor: drag its left edge to change the width (kept per storageKey), double-click to reset.
// The rest of the row keeps at least 240px.
export function CodeDrawer({ open, storageKey, children }) {
  const [width, setWidth] = useState(() => {
    try { const n = Number(localStorage.getItem(storageKey)); return n >= DRAWER_MIN ? n : null } catch { return null }
  })
  const [dragging, setDragging] = useState(false)
  const slot = useRef(null)

  const startResize = (event) => {
    event.preventDefault()
    const handle = event.currentTarget
    handle.setPointerCapture(event.pointerId)
    const startX = event.clientX
    const startW = slot.current?.getBoundingClientRect().width || 600
    // nearest ancestor with a real width (the slot's parent may be display: contents)
    let host = slot.current?.parentElement
    while (host && !host.clientWidth) host = host.parentElement
    const maxW = Math.max(DRAWER_MIN, (host?.clientWidth || 1200) - 240)
    let next = startW
    setDragging(true)
    const move = (e) => {
      next = Math.round(Math.min(maxW, Math.max(DRAWER_MIN, startW + startX - e.clientX)))
      setWidth(next)
    }
    const up = () => {
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', up)
      handle.removeEventListener('pointercancel', up)
      setDragging(false)
      try { localStorage.setItem(storageKey, String(next)) } catch { /* private mode */ }
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', up)
    handle.addEventListener('pointercancel', up)
  }
  const reset = () => { setWidth(null); try { localStorage.removeItem(storageKey) } catch { /* private mode */ } }

  return (
    <div className={`code-editor-slot code-drawer${dragging ? ' resizing' : ''}`} hidden={!open} ref={slot} style={width ? { flexBasis: `${width}px` } : undefined}>
      <div className="code-editor-resize" role="separator" aria-orientation="vertical" aria-label="Resize code editor"
        title="Drag to resize · double-click to reset" onPointerDown={startResize} onDoubleClick={reset} />
      {children}
    </div>
  )
}

export function CodeIcon() {
  return (
    <svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true">
      <path d="M5.5 4.5 2 8l3.5 3.5M10.5 4.5 14 8l-3.5 3.5M9 3 7 13" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

// Editor of one twin file ('graph', 'charts' for the Digital Twin panel, 'charts_app' for the App panel). "Set to local" writes it on this computer; onSaved rebuilds the view.
// columns: names of the session open in the App panel, offered as @session.<name>. Typing @ opens the menu of names
// (codeRefs.js); Insert adds a preset block with its variables already resolved to this twin's columns.
export default function CodeEditor({ file: which = 'graph', onSaved, onClose, onFocusChart = null, columns = null }) {
  const [file, setFile] = useState(null)      // as on disk: { name, path, hash, text }
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('read')    // 'read' | 'save' | ''
  const [message, setMessage] = useState(null) // { error, text }
  const area = useRef(null)
  const [caret, setCaret] = useState(null)    // null until the cursor is put in the code
  const follow = (event) => setCaret(event.target.selectionStart)
  const [symbols, setSymbols] = useState([])
  const [picked, setPicked] = useState(0)      // row of the @ menu
  const [dismissed, setDismissed] = useState(-1) // start of the @token whose menu was closed with Escape
  const [blocksOpen, setBlocksOpen] = useState(false)
  const charWidth = useRef(0)
  const columnsKey = (columns || []).join('\n')
  const allSymbols = useMemo(() => [...symbols, ...sessionSymbols(columnsKey ? columnsKey.split('\n') : [])], [symbols, columnsKey])
  const ref = caret !== null && !blocksOpen ? refAt(text, caret) : null
  const hits = useMemo(() => (ref ? matches(allSymbols, ref.query) : []), [ref?.start, ref?.query, allSymbols])  // eslint-disable-line react-hooks/exhaustive-deps
  const menu = ref && hits.length && ref.start !== dismissed ? ref : null
  useEffect(() => { setPicked(0) }, [ref?.start, ref?.query])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { fetchSymbols(which).then(setSymbols) }, [which])
  const focused = onFocusChart && caret !== null ? chartAt(text, caret) : null
  const focusKey = focused ? JSON.stringify(focused) : ''
  useEffect(() => { onFocusChart?.(focusKey ? JSON.parse(focusKey) : null) }, [focusKey])  // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = file !== null && text !== file.text
  const lines = useMemo(() => Array.from({ length: text.split('\n').length }, (_, i) => i + 1).join('\n'), [text])
  const colored = useMemo(() => highlight(text), [text])

  const read = useCallback(async () => {
    setBusy('read')
    setMessage(null)
    try {
      const body = await request(which)
      setFile(body)
      setText(body.text)
    } catch (e) {
      setMessage({ error: true, text: e.message })
    } finally {
      setBusy('')
    }
  }, [which])

  useEffect(() => { read() }, [read])

  const reload = () => {
    if (!dirty || window.confirm('Discard your edits and load the file from disk?')) read()
  }

  const save = async () => {
    if (!dirty || busy) return
    const left = unresolved(text)
    if (left.length) {
      setMessage({ error: true, text: `Replace ${left.join(', ')} with a column or a name first: put the cursor after it and type @ to pick one.` })
      return
    }
    const sent = text
    setBusy('save')
    setMessage({ text: 'Testing the code on a copy of the twin…' })
    try {
      const body = await request(which, { method: 'POST', body: JSON.stringify({ text: sent, hash: file.hash }) })
      setFile({ ...file, hash: body.hash, text: sent })
      setMessage({ text: `Saved to the local file. Previous version: ${body.backup}` })
      onSaved()
      fetchSymbols(which).then(setSymbols)
    } catch (e) {
      setMessage({ error: true, text: e.message })
    } finally {
      setBusy('')
    }
  }

  // execCommand keeps the native undo history
  const insert = (value) => document.execCommand('insertText', false, value)

  // The @token becomes the literal of the chosen name
  const accept = (symbol) => {
    const box = area.current
    if (!box || !menu) return
    box.focus()
    box.setSelectionRange(menu.start, caret)
    insert(symbol.insert)
    setCaret(box.selectionStart)
  }

  // A preset block at the caret, its variables resolved, indented like the caret's line
  const insertBlock = (block) => {
    const box = area.current
    setBlocksOpen(false)
    if (!box) return
    box.focus()
    const at = box.selectionStart
    const lineStart = text.lastIndexOf('\n', at - 1) + 1
    const line = text.slice(lineStart, at)
    const prefix = line.match(/^ */)[0]
    const code = indented(resolve(block.code, allSymbols), prefix)
    insert((line.trim() ? '\n' + prefix : '') + code)
    setCaret(box.selectionStart)
  }

  const onKeyDown = (event) => {
    if (menu && ['ArrowDown', 'ArrowUp', 'Enter', 'Tab', 'Escape'].includes(event.key)) {
      event.preventDefault()
      if (event.key === 'ArrowDown') setPicked((i) => (i + 1) % hits.length)
      else if (event.key === 'ArrowUp') setPicked((i) => (i + hits.length - 1) % hits.length)
      else if (event.key === 'Escape') setDismissed(menu.start)
      else accept(hits[picked] || hits[0])
      return
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault()
      save()
    } else if (event.key === 'Tab' && !event.shiftKey) {
      event.preventDefault()
      insert('    ')
    } else if (event.key === 'Enter' && !event.ctrlKey && !event.shiftKey) {
      event.preventDefault()
      const before = text.slice(0, area.current.selectionStart)
      const line = before.slice(before.lastIndexOf('\n') + 1)
      insert('\n' + line.match(/^ */)[0] + (line.trimEnd().endsWith(':') ? '    ' : ''))
    }
  }

  // Where the @ menu goes: under the caret's line, at its column (the mono font has one width per character)
  const menuStyle = useMemo(() => {
    if (!menu) return null
    if (!charWidth.current && area.current) {
      const canvas = document.createElement('canvas').getContext('2d')
      canvas.font = getComputedStyle(area.current).font
      charWidth.current = canvas.measureText('0'.repeat(20)).width / 20
    }
    const before = text.slice(0, menu.start)
    const row = before.split('\n').length
    const col = before.length - before.lastIndexOf('\n') - 1
    return { top: PAD.top + row * LINE_PX, left: PAD.left + col * (charWidth.current || 7.2) }
  }, [menu?.start, text])  // eslint-disable-line react-hooks/exhaustive-deps

  const blocks = BLOCKS[which] || []

  return (
    <aside className="code-editor" aria-label="Code editor">
      <div className="code-editor-bar">
        <span className="code-editor-name" title={file?.path}><CodeIcon /> {file?.name || FILE_NAMES[which]}{dirty ? ' •' : ''}</span>
        {blocks.length > 0 && (
          <span className="code-editor-insert">
            <button type="button" className="playback-pill" onClick={() => setBlocksOpen((open) => !open)} disabled={file === null || busy !== ''}
              aria-haspopup="menu" aria-expanded={blocksOpen} title="Insert a preset block at the cursor; only its @variables are left to change">Insert ▾</button>
            {blocksOpen && (
              <ul className="code-editor-blocks" role="menu">
                {blocks.map((block) => (
                  <li key={block.name} role="menuitem">
                    <button type="button" onMouseDown={(event) => event.preventDefault()} onClick={() => insertBlock(block)}>
                      <span>{block.name}</span><small>{block.about}</small>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </span>
        )}
        <button type="button" className="playback-pill" onClick={reload} disabled={busy !== ''}>Reload file</button>
        <button type="button" className="playback-pill code-editor-save" onClick={save} disabled={!dirty || busy !== ''} title="Ctrl + S">
          {busy === 'save' ? 'Saving…' : 'Set to local'}
        </button>
        <button type="button" className="playback-pill" onClick={onClose} aria-label="Close the code editor">×</button>
      </div>
      <div className="code-editor-scroll">
        <pre className="code-editor-lines" aria-hidden="true">{lines}</pre>
        <div className="code-editor-text">
          <pre aria-hidden="true">{colored}{'\n'}</pre>
          <textarea
            ref={area}
            value={text}
            onChange={(event) => { setText(event.target.value); follow(event) }}
            onSelect={follow}
            onClick={follow}
            onKeyUp={follow}
            onKeyDown={onKeyDown}
            readOnly={file === null || busy !== ''}
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
            wrap="off"
            aria-label={`Code of ${FILE_NAMES[which]}`}
          />
          {menu && (
            <ul className="code-editor-menu" role="listbox" aria-label="Columns and names" style={menuStyle}>
              {hits.map((symbol, i) => (
                <li key={symbol.ref} role="option" aria-selected={i === picked} className={i === picked ? 'active' : ''}
                  onMouseDown={(event) => event.preventDefault()} onClick={() => accept(symbol)}>
                  <span className="code-editor-menu-ref">{symbol.ref}</span>
                  <span className="code-editor-menu-insert">{symbol.insert}</span>
                  <small>{symbol.about}</small>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      {message && <pre className={`code-editor-message${message.error ? ' error' : ''}`} role="status">{message.text}</pre>}
    </aside>
  )
}
