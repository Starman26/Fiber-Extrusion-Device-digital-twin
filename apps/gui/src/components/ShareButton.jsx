import { useEffect, useRef, useState } from 'react'
import { cloud } from '../experiments.js'
import { saveShareBase, shareBase, shareLink, sharesOtherDatabase, startShare, stopShare, useShare } from '../share.js'

/** Share the live dashboard through a link, view only (share.js). Shown in the Digital Twin bar. */
export default function ShareButton() {
  const share = useShare()
  const [open, setOpen] = useState(false)
  const [base, setBase] = useState(shareBase)
  const [copied, setCopied] = useState(false)
  const box = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const away = (event) => { if (!box.current?.contains(event.target)) setOpen(false) }
    window.addEventListener('pointerdown', away)
    return () => window.removeEventListener('pointerdown', away)
  }, [open])

  if (!cloud) return null
  const link = share.code ? shareLink(share.code, base.trim() || shareBase()) : ''
  const local = /^https?:\/\/(127\.0\.0\.1|localhost)[:/]/.test(link)
  const copy = () => {
    navigator.clipboard.writeText(link).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }, () => {})
  }
  const editBase = (value) => { setBase(value); saveShareBase(value) }

  return (
    <span className="share" ref={box}>
      <button type="button" className={`code-toggle share-toggle${share.code ? ' on' : ''}`} aria-expanded={open} title="Share this dashboard through a link, view only" onClick={() => setOpen((value) => !value)}>
        {share.code ? `Sharing · ${share.viewers.length} watching` : 'Share'}
      </button>
      {open && (
        <div className="twin-version-pop share-pop" role="dialog" aria-label="Share this dashboard">
          <p className="twin-version-head"><strong>Share this dashboard</strong>{share.code && <code className="share-code" aria-label="Session code">{share.code}</code>}</p>
          {!share.code ? (
            <>
              <p className="twin-version-note">Viewers open a link, type their name and watch the run live. They cannot change anything, and they are not told which failure you inject.</p>
              <button type="button" className="playback-pill" disabled={share.busy} onClick={startShare}>{share.busy ? 'Starting…' : 'Start sharing'}</button>
            </>
          ) : (
            <>
              <p className="twin-version-sub">Link for viewers</p>
              <div className="twin-version-save">
                <input className="field-input" readOnly value={link} aria-label="Link for viewers" onFocus={(e) => e.target.select()} />
                <button type="button" className="playback-pill" onClick={copy}>{copied ? 'Copied' : 'Copy link'}</button>
              </div>
              {local && <p className="twin-version-note">This link only opens on this computer. Put the address of the hosted viewer page below to share it with others.</p>}
              {sharesOtherDatabase() && <p className="twin-version-note">This project uses another database than the one the viewer page was built with: build the viewer page with this project's database.</p>}
              <p className="twin-version-sub">Viewer page</p>
              <div className="twin-version-save">
                <input className="field-input" value={base} placeholder="https://…" aria-label="Viewer page" onChange={(e) => editBase(e.target.value)} />
              </div>
              <p className="twin-version-sub">Watching · {share.viewers.length}</p>
              <p className="twin-version-note">{share.viewers.length ? share.viewers.join(', ') : 'Nobody yet.'}</p>
              {share.note && <p className="twin-version-note">{share.note}</p>}
              <button type="button" className="playback-pill" onClick={stopShare}>Stop sharing</button>
            </>
          )}
          {share.error && <p className="twin-version-note error">{share.error}</p>}
        </div>
      )}
    </span>
  )
}
