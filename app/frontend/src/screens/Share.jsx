import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronRight, Stethoscope, UserPlus, ShieldCheck, Copy, ExternalLink, Clock, History } from 'lucide-react'
import { api } from '../api'
import { Avatar, Button, Card, Checkbox, Chip, cx, ErrorBox, Label, Loading, Screen, Sheet, useApi } from '../components/ui'
import { ago, fmtDate } from '../lib/format'
import { useDemo } from '../App'

const STATUS = { active: ['Sharing', 'bg-sage-100 text-sage-700'], paused: ['Paused', 'bg-sand-100 text-sand-700'], stopped: ['Stopped', 'bg-blush-100 text-muted'], expired: ['Access ended', 'bg-blush-100 text-muted'] }

export default function Share() {
  const nav = useNavigate()
  const { data, error, loading, reload } = useApi('/share/recipients')
  const [inviting, setInviting] = useState(false)
  if (loading && !data) return <Loading />
  if (error) return <ErrorBox error={error} />
  const people = data.recipients.filter((r) => r.status !== 'stopped')

  return (
    <Screen title="Share" subtitle="Help others understand you, on your terms">
      <div className="flex items-center justify-between pt-2">
        <div className="font-semibold">People you share with</div>
        <span className="text-xs text-muted">{people.length} {people.length === 1 ? 'person' : 'people'}</span>
      </div>
      <div className="space-y-2">
        {people.map((p) => {
          const cats = data.categories.filter((c) => p.categories[c.key]).map((c) => c.label)
          const [label, cls] = STATUS[p.status]
          return (
            <button key={p.id} onClick={() => nav(`/share/person/${p.id}`)} className="block w-full text-left">
              <Card className="flex items-center gap-3 hover:shadow-md">
                <Avatar name={p.name} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-semibold">{p.name}</span>
                    {p.status !== 'active' && <span className={cx('rounded-full px-2 py-0.5 text-xs font-semibold', cls)}>{label}</span>}
                  </div>
                  <div className="text-xs text-plum-600">{p.relationship}</div>
                  <div className="mt-0.5 truncate text-xs text-muted">
                    {cats.length ? cats.join(', ') : 'Nothing shared yet'}
                  </div>
                  {p.last_viewed && <div className="text-xs text-muted">Last viewed {ago(p.last_viewed.replace(' ', 'T') + 'Z')}</div>}
                </div>
                <ChevronRight size={18} className="text-muted" />
              </Card>
            </button>
          )
        })}
      </div>
      <Button variant="soft" className="w-full" onClick={() => setInviting(true)}><UserPlus size={16} /> Invite someone to share</Button>

      <button onClick={() => nav('/share/visit')} className="block w-full text-left">
        <Card className="flex items-center gap-3 hover:shadow-md">
          <Stethoscope size={18} className="text-plum-700" />
          <div className="flex-1"><div className="text-sm font-semibold">Prepare for a doctor visit</div><div className="text-xs text-muted">A one-page summary of your logs and questions to ask</div></div>
          <ChevronRight size={18} className="text-muted" />
        </Card>
      </button>

      {data.invites?.length > 0 && (
        <>
          <div className="pt-2 font-semibold">Waiting to accept</div>
          {data.invites.map((i) => (
            <Card key={i.id} className="flex items-center gap-3">
              <Clock size={18} className="shrink-0 text-muted" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-semibold">{i.name} · {i.relationship}</div>
                <div className="truncate text-xs text-muted">{i.email} · {i.status === 'expired' ? 'link expired' : `link expires ${fmtDate(i.expires_at.slice(0, 10))}`}</div>
              </div>
              <button className="text-sm font-semibold text-red-700" onClick={async () => { await api(`/share/invites/${i.id}`, { method: 'DELETE' }); reload() }}>Cancel</button>
            </Card>
          ))}
        </>
      )}

      <button onClick={() => nav('/share/activity')} className="block w-full text-left">
        <Card className="flex items-center gap-3 hover:shadow-md">
          <History size={18} className="text-plum-700" />
          <div className="flex-1"><div className="text-sm font-semibold">Sharing activity</div><div className="text-xs text-muted">Who opened what, and every change you made</div></div>
          <ChevronRight size={18} className="text-muted" />
        </Card>
      </button>

      <div className="flex gap-2 rounded-2xl bg-white/70 p-3 text-xs text-muted">
        <ShieldCheck size={16} className="shrink-0 text-sage-600" />
        <div><span className="font-semibold text-ink">Private by default.</span> Each person sees only the categories you turn on, only after accepting your invite with their own account. Once they accept, what you log in those categories shows up for them automatically. You can pause, set an end date or stop at any time.</div>
      </div>

      {inviting && <InviteSheet categories={data.categories} onClose={() => setInviting(false)} onDone={() => { setInviting(false); reload() }} />}
    </Screen>
  )
}

const ACCESS = [[null, 'Until I stop it'], [30, '30 days'], [90, '90 days']]

// Invite flow: the owner names the person, their email and exactly what they may see. The server returns a one-time
// link (only its hash is stored). The link works for 7 days, once, and only for an account with that email.
function InviteSheet({ categories, onClose, onDone }) {
  const { flash, openInvite } = useDemo()
  const [f, setF] = useState({ name: '', relationship: 'Partner', email: '', access_days: null })
  const [cats, setCats] = useState({ mood: true })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [made, setMade] = useState(null)
  const link = made && `${window.location.origin}${made.path}`
  const submit = async () => {
    setBusy(true); setErr(null)
    try {
      setMade(await api('/share/invites', { method: 'POST', body: { ...f, categories: Object.keys(cats).filter((k) => cats[k]) } }))
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const copy = async () => { try { await navigator.clipboard.writeText(link); flash('Link copied') } catch { flash('Copy the link from the box') } }
  const input = 'w-full rounded-xl border border-blush-200 bg-white px-3 py-2.5 text-[15px] outline-none focus:border-plum-500'

  if (made) {
    return (
      <Sheet title="Invite ready" onClose={onDone}>
        <div className="space-y-3 pb-4">
          <p className="text-sm">Send this link to <b>{made.invite.name}</b> ({made.invite.email}). It works once, for 7 days, and only for an account with that email.</p>
          <div className="break-all rounded-xl bg-blush-50 p-3 font-mono text-xs">{link}</div>
          <Button className="w-full" onClick={copy}><Copy size={16} /> Copy link</Button>
          {openInvite && <Button variant="outline" className="w-full" onClick={() => openInvite(made.token)}><ExternalLink size={16} /> Demo: open the link as {made.invite.name.split(' ')[0]}</Button>}
          <div className="text-xs text-muted">MenoEase doesn't email it for you in this prototype. You'll see it under "Waiting to accept" until it's used, and you can cancel it there.</div>
        </div>
      </Sheet>
    )
  }
  return (
    <Sheet title="Invite someone" onClose={onClose}>
      <div className="space-y-3 pb-4">
        <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Their name" className={input} />
        <select value={f.relationship} onChange={(e) => setF({ ...f, relationship: e.target.value })} className={input}>
          {['Partner', 'Husband', 'Wife', 'Daughter', 'Son', 'Sister', 'Mother', 'Friend', 'Coworker'].map((r) => <option key={r}>{r}</option>)}
        </select>
        <input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} placeholder="Their email (only they can accept)" className={input} />
        <Label>What can they see?</Label>
        <div className="space-y-2">
          {categories.map((c) => <Checkbox key={c.key} label={c.label} checked={!!cats[c.key]} onChange={(v) => setCats({ ...cats, [c.key]: v })} />)}
        </div>
        <Label>For how long?</Label>
        <div className="flex gap-2">
          {ACCESS.map(([d, l]) => <Chip key={l} active={f.access_days === d} onClick={() => setF({ ...f, access_days: d })}>{l}</Chip>)}
        </div>
        <ErrorBox error={err} />
        <Button className="w-full" loading={busy} disabled={!f.name.trim() || !f.email.includes('@') || busy} onClick={submit}>Create invite link</Button>
      </div>
    </Sheet>
  )
}
