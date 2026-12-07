import { useEffect, useState } from 'react'

let state = { loading: true, signed_in: false }
const listeners = new Set()

const publish = (next) => {
  state = next
  for (const listener of listeners) listener(state)
}

export async function postJson(url, body) {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
  return res.json()
}

export async function refreshSession() {
  try {
    const res = await fetch('/api/orion/session')
    const data = await res.json()
    publish({ ...data, loading: false })
  } catch (error) {
    publish({ loading: false, signed_in: false, ok: false, error: error.message })
  }
  return state
}

export async function sendCode(email) {
  return postJson('/api/orion/send-code', { email })
}

export async function verifyCode(email, code) {
  const data = await postJson('/api/orion/verify', { email, code })
  if (data.ok) publish({ ...data, loading: false })
  return data
}

export async function signOut() {
  const data = await postJson('/api/orion/sign-out')
  publish({ loading: false, signed_in: false, email: state.email })
  return data
}

export function useOrionSession() {
  const [value, setValue] = useState(state)
  useEffect(() => {
    listeners.add(setValue)
    if (state.loading && listeners.size === 1) refreshSession()
    else setValue(state)
    return () => { listeners.delete(setValue) }
  }, [])
  return value
}
