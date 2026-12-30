import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Lock, MailCheck, ShieldCheck, XCircle } from 'lucide-react'
import { api } from '../api'
import { Avatar, Button, Card, ErrorBox, Label, Loading } from '../components/ui'
import { fmtDate } from '../lib/format'
import SignIn from './SignIn'

const ENDED = {
  expired: 'This invite link has expired. Links work for 7 days. Ask for a new one.',
  revoked: 'This invite was cancelled.',
  accepted: 'This invite has already been used. Each link works once.',
}

// Opened from an invite link (#/invite/<token>). Shows exactly what will be shared before anyone signs in, then
// accepts it for the signed-in account. The server only accepts it for the email address the invite was sent to.
export default function AcceptInvite({ me, users, onSignedIn, onAccepted, signOut }) {
  const { token } = useParams()
  const nav = useNavigate()
  const [inv, setInv] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api(`/invites/${token}`).then(setInv).catch(setErr) }, [token])

  const accept = async () => {
    setBusy(true); setErr(null)
    try { await api(`/invites/${token}/accept`, { method: 'POST' }); onAccepted() } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  if (err && !inv) return <Frame><Card className="flex gap-3"><XCircle className="shrink-0 text-red-600" /><div>{err.message}</div></Card><Home nav={nav} /></Frame>
  if (!inv) return <Loading label="Checking invite" />
  if (inv.status !== 'pending') return <Frame><Card className="flex gap-3"><XCircle className="shrink-0 text-muted" /><div>{ENDED[inv.status]}</div></Card><Home nav={nav} /></Frame>

  const what = <Grant inv={inv} />
  if (!me) {
    return (
      <div className="flex h-full flex-col">
        <div className="px-6 pt-6">{what}</div>
        <div className="min-h-0 flex-1">
          <SignIn users={users} invite={{ ...inv, token }} startOn="signup"
            onSignedIn={async (u) => {
              // New account: sign-up already accepted it (the server answers 409 "accepted"). Existing account: accept now.
              let ok = true
              try { await api(`/invites/${token}/accept`, { method: 'POST' }) } catch (e) { if (e.status !== 409) { setErr(e); ok = false } }
              ok ? onAccepted(u) : onSignedIn(u)
            }} />
        </div>
      </div>
    )
  }

  return (
    <Frame>
      {what}
      <Card>
        <div className="flex items-center gap-3"><Avatar name={me.name} /><div><div className="font-semibold">{me.name}</div><div className="text-xs text-muted">Signed in as {me.email}</div></div></div>
        <ErrorBox error={err} />
        <Button className="mt-3 w-full" loading={busy} disabled={busy} onClick={accept}><MailCheck size={16} /> Accept invite</Button>
        <button onClick={signOut} className="mt-2 w-full text-center text-sm font-medium text-muted">Use a different account</button>
      </Card>
    </Frame>
  )
}

function Grant({ inv }) {
  const first = inv.owner_name.split(' ')[0]
  return (
    <Card tone="blush" className="mb-4">
      <Label>Invite from {inv.owner_name}</Label>
      <div className="mt-2 text-sm">
        You'll see <b>{inv.categories.join(', ') || 'nothing yet'}</b>, read-only, plus simple ideas for how you can help. {first} can change or stop this at any time.
      </div>
      <div className="mt-2 flex items-center gap-1.5 text-xs text-muted"><Lock size={13} /> Sent to {inv.email_hint} · link expires {fmtDate(inv.expires_at.slice(0, 10))}
        {inv.access_days ? ` · access lasts ${inv.access_days} days` : ''}</div>
    </Card>
  )
}

function Frame({ children }) {
  return (
    <div className="no-scrollbar fade-in h-full overflow-y-auto px-6 pb-8 pt-10">
      <h1 className="mb-4 font-display text-[28px] font-semibold text-plum-900">You're invited</h1>
      {children}
      <div className="mt-6 flex gap-2 text-xs text-muted">
        <ShieldCheck size={16} className="shrink-0 text-sage-600" />
        <div>Only the person the invite was addressed to can accept it. Each time you open what's shared, the owner can see it.</div>
      </div>
    </div>
  )
}

function Home({ nav }) {
  return <Button variant="soft" className="mt-4 w-full" onClick={() => nav('/')}>Go to MenoEase</Button>
}
