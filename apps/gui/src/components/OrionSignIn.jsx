import { useEffect, useRef, useState } from 'react'
import { sendCode, signOut, useOrionSession, verifyCode } from '../orionSession.js'

export default function OrionSignIn() {
  const session = useOrionSession()
  const [open, setOpen] = useState(false)
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [step, setStep] = useState('email')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const boxRef = useRef(null)

  useEffect(() => {
    if (!email && session.email) setEmail(session.email)
  }, [session.email, email])

  // Other parts of the app (the home quick actions) open this through an 'orion:signin' event
  useEffect(() => {
    const show = () => { setStep('email'); setMessage(''); setOpen(true) }
    window.addEventListener('orion:signin', show)
    return () => window.removeEventListener('orion:signin', show)
  }, [])

  useEffect(() => {
    if (!open) return undefined
    const close = (event) => { if (!boxRef.current?.contains(event.target)) setOpen(false) }
    const onKey = (event) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  if (session.loading) return null

  const askCode = async (event) => {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    const data = await sendCode(email.trim())
    setBusy(false)
    if (!data.ok) { setMessage(data.error || 'Could not send the code.'); return }
    setStep('code')
    setCode('')
    setMessage(`We sent a 6-digit code to ${data.email}.`)
  }

  const confirm = async (event) => {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    const data = await verifyCode(email.trim(), code.trim())
    setBusy(false)
    if (!data.ok) { setMessage(data.error || 'Invalid code.'); return }
    setStep('email')
    setOpen(false)
  }

  const leave = async () => {
    setBusy(true)
    await signOut()
    setBusy(false)
    setOpen(false)
  }

  return (
    <div className="orion-account" ref={boxRef}>
      {session.signed_in ? (
        <button
          type="button"
          className={`orion-avatar ${open ? 'active' : ''}`}
          title={`MCP Account: ${session.email}`}
          aria-label={`MCP Account ${session.email}`}
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          {String(session.email || '?').slice(0, 1).toUpperCase()}
        </button>
      ) : (
        <button type="button" className="playback-pill orion-signin" aria-haspopup="dialog" onClick={() => { setStep('email'); setMessage(''); setOpen(true) }}>
          Sign in for MCP
        </button>
      )}
      {open && session.signed_in && (
        <div className="orion-pop">
          <p className="orion-pop-title">MCP Account</p>
          <p className="orion-pop-email">{session.email}</p>
          <p className="orion-pop-meta">{[session.team, session.role].filter(Boolean).join(' · ')}</p>
          <button type="button" className="ai-btn" disabled={busy} onClick={leave}>Sign out</button>
        </div>
      )}
      {open && !session.signed_in && (
        <div className="orion-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setOpen(false) }}>
        <div className="orion-modal" role="dialog" aria-modal="true" aria-labelledby="orion-modal-title">
          <button type="button" className="orion-modal-x" aria-label="Close" onClick={() => setOpen(false)}>
            <svg viewBox="0 0 12 12" aria-hidden="true">
              <path d="M3 3l6 6M9 3L3 9" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            </svg>
          </button>
          <h2 id="orion-modal-title" className="orion-modal-title">Sign in for MCP</h2>
          <p className="orion-pop-meta">
            {session.expired ? 'Your session expired. ' : ''}The AI agents reach the machines through the MCP with this account.
          </p>
          {step === 'email' ? (
            <form onSubmit={askCode}>
              <label className="orion-field-label" htmlFor="orion-email">Email</label>
              <input
                id="orion-email"
                className="ai-input"
                type="email"
                autoComplete="email"
                value={email}
                placeholder="you@example.com"
                autoFocus
                onChange={(event) => setEmail(event.target.value)}
              />
              <button type="submit" className="ai-btn primary orion-modal-submit" disabled={busy || !email.includes('@')}>
                {busy ? 'Sending…' : 'Send code'}
              </button>
            </form>
          ) : (
            <form onSubmit={confirm}>
              <label className="orion-field-label" htmlFor="orion-code">Code sent to {email}</label>
              <input
                id="orion-code"
                className="ai-input"
                inputMode="numeric"
                autoComplete="one-time-code"
                value={code}
                placeholder="6-digit code"
                autoFocus
                onChange={(event) => setCode(event.target.value)}
              />
              <div className="ai-row-actions orion-modal-submit">
                <button type="button" className="ai-btn" disabled={busy} onClick={() => { setStep('email'); setMessage('') }}>Back</button>
                <button type="submit" className="ai-btn primary" disabled={busy || code.trim().length < 6}>
                  {busy ? 'Checking…' : 'Sign in'}
                </button>
              </div>
            </form>
          )}
          {message && <p className="orion-pop-message">{message}</p>}
        </div>
        </div>
      )}
    </div>
  )
}
