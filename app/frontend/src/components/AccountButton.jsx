import { useEffect, useState } from 'react'
import { Download, HeartPulse, LogOut, RotateCcw, Trash2, Watch } from 'lucide-react'
import { api, downloadMyData } from '../api'
import { Avatar, Button, ErrorBox, Sheet } from './ui'
import { useDemo } from '../App'

export const OPEN_ACCOUNT = 'menoease:open-account'        // Home's health badge opens this sheet
export const HEALTH_CHANGED = 'menoease:health-changed'     // Home reloads its badge

// Avatar in the header that opens the account sheet: health data sharing, your data (export, delete), sign out,
// restore demo data.
export default function AccountButton() {
  const { mode, me, signOut, reset, flash } = useDemo()
  const [open, setOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [pw, setPw] = useState('')
  const [err, setErr] = useState(null)
  useEffect(() => {
    const show = () => setOpen(true)
    window.addEventListener(OPEN_ACCOUNT, show)
    return () => window.removeEventListener(OPEN_ACCOUNT, show)
  }, [])
  if (!me) return null
  const row = 'flex w-full items-center gap-3 rounded-xl bg-blush-50 p-3 text-left text-sm font-medium'
  const del = async () => {
    setErr(null)
    try { await api('/me/delete', { method: 'POST', body: { password: pw } }); setOpen(false); flash('Account and data deleted'); signOut() } catch (e) { setErr(e) }
  }
  return (
    <>
      <button onClick={() => setOpen(true)} aria-label="Account"><Avatar name={me.name} className="h-9 w-9 text-xs" /></button>
      {open && (
        <Sheet title="Your account" onClose={() => { setOpen(false); setDeleting(false) }}>
          <div className="flex items-center gap-3 pb-4">
            <Avatar name={me.name} />
            <div className="min-w-0"><div className="font-semibold">{me.name}</div><div className="truncate text-xs text-muted">{me.email}{me.synthetic ? ' · demo account' : ''}</div></div>
          </div>
          {!deleting ? (
            <div className="space-y-2 pb-4">
              {me.role === 'primary' && <HealthSources />}
              <button onClick={() => downloadMyData().catch((e) => flash(e.message))} className={row}><Download size={18} className="text-plum-700" /> Download my data (JSON)</button>
              <button onClick={() => setDeleting(true)} className={row}><Trash2 size={18} className="text-red-700" /> Delete my account and data</button>
              {mode === 'app' && <button onClick={() => { setOpen(false); reset() }} className={row}><RotateCcw size={18} className="text-plum-700" /> Restore demo data</button>}
              <button onClick={() => { setOpen(false); signOut() }} className={row}><LogOut size={18} className="text-plum-700" /> Sign out</button>
              <p className="pt-2 text-xs text-muted">MenoEase explains patterns in your own logs and general information. It is not medical advice. For urgent symptoms, call your doctor or emergency services.</p>
            </div>
          ) : (
            <div className="space-y-3 pb-4">
              <p className="text-sm">This permanently deletes your log, sharing, notes, reports and chat. Anyone you share with loses access right away. Enter your password to confirm.</p>
              <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" placeholder="Password"
                className="w-full rounded-xl border border-blush-200 bg-white px-3.5 py-3 text-[15px] outline-none focus:border-plum-500" />
              <ErrorBox error={err} />
              <div className="grid grid-cols-2 gap-2">
                <Button variant="soft" onClick={() => setDeleting(false)}>Cancel</Button>
                <Button variant="danger" disabled={!pw} onClick={del}>Delete forever</Button>
              </div>
            </div>
          )}
        </Sheet>
      )}
    </>
  )
}

const SOURCES = [
  { key: 'apple_health', label: 'Apple Health', icon: HeartPulse },
  { key: 'fitbit', label: 'Fitbit', icon: Watch },
]

// Health data sharing: connect Apple Health or Fitbit so sleep, heart rate and steps sync into MenoEase.
// SIMULATED in this prototype: the switch changes which source the app shows; the tracker data itself is synthetic.
function HealthSources() {
  const { flash } = useDemo()
  const [current, setCurrent] = useState(undefined)       // undefined = loading, null = nothing connected
  const [busy, setBusy] = useState(null)
  useEffect(() => {
    api('/me/profile').then((p) => setCurrent(p.wearable_source || null)).catch(() => setCurrent(null))
  }, [])
  const toggle = async (s) => {
    const on = current?.startsWith(s.label)
    setBusy(s.key)
    try {
      const p = await api('/me/health-source', { method: 'POST', body: { source: on ? null : s.key } })
      setCurrent(p.wearable_source || null)
      window.dispatchEvent(new Event(HEALTH_CHANGED))
      flash(on ? `${s.label} disconnected` : `${s.label} connected`)
    } catch (e) { flash(e.message) } finally { setBusy(null) }
  }
  return (
    <div className="mb-2 rounded-xl border border-blush-200 p-3">
      <div className="text-sm font-semibold">Health data sharing</div>
      <div className="mb-2 text-xs text-muted">Sync sleep, heart rate and steps into MenoEase. One source at a time.</div>
      {SOURCES.map((s) => {
        const on = !!current?.startsWith(s.label)
        const Icon = s.icon
        return (
          <div key={s.key} className="flex items-center gap-3 py-1.5">
            <Icon size={18} className="text-plum-700" />
            <div className="flex-1 text-sm font-medium">{s.label}{on && <span className="ml-1.5 text-xs font-normal text-sage-700">Connected</span>}</div>
            <button role="switch" aria-checked={on} aria-label={`${s.label} data sharing`} disabled={current === undefined || busy}
              onClick={() => toggle(s)}
              className={`relative h-6 w-11 rounded-full transition ${on ? 'bg-plum-700' : 'bg-blush-200'} disabled:opacity-60`}>
              <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? 'left-[22px]' : 'left-0.5'}`} />
            </button>
          </div>
        )
      })}
      <div className="pt-1 text-[11px] text-muted">Demo: the connection is simulated and the tracker data is synthetic.</div>
    </div>
  )
}
