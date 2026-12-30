// Small API client.
//  * X-Demo-Session: which demo sandbox (a private copy of the database for this browser).
//  * Authorization: the bearer token from sign-in. The server decides who you are from this token alone.
// The phone app (/app/) keeps the token in localStorage so you stay signed in; the laptop showcase keeps it in
// sessionStorage, so the presenter's role switching never touches a phone-app sign-in in another tab.
import { APP_MODE } from './lib/mode'

const SANDBOX = 'menoease.session'
const PERSONA_KEY = 'menoease.persona'
const TOKEN = APP_MODE ? 'menoease.token' : 'menoease.showcase.token'
const store = APP_MODE ? localStorage : sessionStorage

export const getToken = () => store.getItem(TOKEN)
export const setToken = (t) => (t ? store.setItem(TOKEN, t) : store.removeItem(TOKEN))
export const SIGNED_OUT = 'menoease:signed-out'

// Which synthetic persona the demo shows ('diane' = the original demo data). Survives reloads and "Reset demo".
export const getPersona = () => localStorage.getItem(PERSONA_KEY) || 'diane'
const personaQuery = (p) => (p && p !== 'diane' ? `?persona=${encodeURIComponent(p)}` : '')

async function createSandbox() {
  let r = await fetch(`/api/demo/session${personaQuery(getPersona())}`, { method: 'POST' })
  if (!r.ok && getPersona() !== 'diane') {            // a stale persona id: fall back to the original demo
    localStorage.removeItem(PERSONA_KEY)
    r = await fetch('/api/demo/session', { method: 'POST' })
  }
  if (!r.ok) throw new Error('Backend not reachable. Is the API running on port 8000?')
  return r.json()
}

let creating = null                                     // one sandbox even when several calls start at once
async function ensureSession(force = false) {
  const sid = localStorage.getItem(SANDBOX)
  if (sid && !force) return sid
  if (!creating) {
    creating = createSandbox()
      .then((d) => { localStorage.setItem(SANDBOX, d.session_id); return d.session_id })
      .finally(() => { creating = null })
  }
  return creating
}

export async function api(path, { method = 'GET', body } = {}, retry = true) {
  const sid = await ensureSession()
  const headers = { 'Content-Type': 'application/json', 'X-Demo-Session': sid }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const r = await fetch(`/api${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined })
  // A reply to a request sent with an OLDER sign-in (for example one still loading when "Viewing as" switched to
  // another person) must not sign out the person who is signed in now: only act if the token is still current.
  const current = () => token && getToken() === token
  if (r.status === 410 && retry) {                     // sandbox gone (server restarted or reset elsewhere)
    await ensureSession(true)
    if (current()) { setToken(null); window.dispatchEvent(new Event(SIGNED_OUT)) }
    return api(path, { method, body }, false)
  }
  if (r.status === 401 && current() && !path.startsWith('/auth/login') && !path.startsWith('/me/delete')) {
    setToken(null)                                     // session expired or revoked
    window.dispatchEvent(new Event(SIGNED_OUT))
  }
  const data = await r.json().catch(() => ({}))
  if (!r.ok) { const e = new Error(data.detail || `Request failed (${r.status})`); e.status = r.status; throw e }
  return data
}

// ---- accounts
async function startSession(res) {
  // The account may live in another demo copy (signed up in another browser or tab): switch this browser to it.
  if (res.session_id && res.session_id !== localStorage.getItem(SANDBOX)) localStorage.setItem(SANDBOX, res.session_id)
  setToken(res.token); return res.user
}
export const login = (email, password) => api('/auth/login', { method: 'POST', body: { email, password } }).then(startSession)
export const signup = (body) => api('/auth/signup', { method: 'POST', body }).then(startSession)
export const demoLogin = (userId) => api('/demo/login', { method: 'POST', body: { user_id: userId } }).then(startSession)
export async function logout() {
  try { if (getToken()) await api('/auth/logout', { method: 'POST' }) } finally { setToken(null) }
}

// Re-creates this browser's sandbox. With no argument it keeps the current persona.
export async function resetDemo(persona = getPersona()) {
  const sid = await ensureSession()
  const r = await fetch(`/api/demo/reset${personaQuery(persona)}`, { method: 'POST', headers: { 'X-Demo-Session': sid } })
  if (!r.ok) throw new Error('Could not reset the demo')
  localStorage.setItem(PERSONA_KEY, persona)
  setToken(null)                                       // reset re-creates the demo data and signs everyone out
                                                       // (accounts made by sign-up are kept)
}

export async function downloadMyData() {
  const data = await api('/me/export')
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: `menoease-export-${data.exported_at.slice(0, 10)}.json` })
  a.click(); URL.revokeObjectURL(url)
}

export async function fetchPersonas() {
  const r = await fetch('/api/demo/personas')
  if (!r.ok) throw new Error('Could not load personas')
  return r.json()
}