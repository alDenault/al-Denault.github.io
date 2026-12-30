import { Eye, ShieldAlert, ShieldCheck, Settings2, UserPlus, FileText, UserX } from 'lucide-react'
import { Card, Empty, ErrorBox, Loading, Screen, useApi } from '../components/ui'
import { ago } from '../lib/format'

const ICON = {
  view: Eye, 'access.denied': ShieldAlert, 'share.updated': Settings2, 'invite.created': UserPlus, 'invite.accepted': UserPlus,
  'invite.revoked': UserX, 'report.shared': FileText, 'recipient.deleted_account': UserX,
}
const LABEL = { symptoms: 'Symptoms', cycle: 'Cycle', sleep: 'Sleep', heart_rate: 'Heart rate', steps: 'Steps', mood: 'Mood', notes: 'Log notes' }

function describe(a) {
  const d = a.detail || {}
  if (a.kind === 'share.updated') {
    const bits = []
    if (d.granted?.length) bits.push(`shared ${d.granted.map((k) => LABEL[k]).join(', ')}`)
    if (d.removed?.length) bits.push(`hid ${d.removed.map((k) => LABEL[k]).join(', ')}`)
    if (d.status) bits.push(`${d.status[1] === 'active' ? 'resumed' : d.status[1]} sharing`)
    if (d.expires_at) bits.push(d.expires_at[1] ? `access ends ${d.expires_at[1].slice(0, 10)}` : 'removed the end date')
    return `${d.name}: ${bits.join(', ')}`
  }
  if (a.kind === 'invite.created') return `Invited ${d.name} (${d.email})`
  if (a.kind === 'invite.revoked') return `Cancelled the invite for ${d.name}`
  if (a.kind === 'invite.accepted') return `Accepted your invite${d.categories?.length ? `: ${d.categories.map((k) => LABEL[k]).join(', ')}` : ''}`
  if (a.kind === 'access.denied') return `Was refused (${d.reason || 'no access'})`
  if (a.kind === 'view') return `${a.text}${a.categories?.length ? ` · ${a.categories.join(', ')}` : ''}`
  return a.text
}

// Share -> Activity: who opened what, and every change to who can see what. Read straight from the server's logs.
export default function Activity() {
  const { data, error, loading } = useApi('/share/activity?limit=80')
  if (loading && !data) return <Loading />
  return (
    <Screen title="Sharing activity" subtitle="Every view and every change, newest first" back="/share">
      <ErrorBox error={error} />
      {data?.length === 0 && <Empty icon={ShieldCheck} title="Nothing yet">When someone opens what you share, or you change who sees what, it shows up here.</Empty>}
      <Card className="divide-y divide-blush-100 p-0">
        {(data || []).map((a, i) => {
          const Icon = ICON[a.kind] || Settings2
          return (
            <div key={i} className="flex gap-3 px-4 py-3">
              <Icon size={18} className={a.kind === 'access.denied' ? 'mt-0.5 shrink-0 text-red-600' : 'mt-0.5 shrink-0 text-plum-600'} />
              <div className="min-w-0 flex-1">
                <div className="text-sm"><span className="font-semibold">{a.who}</span> · {describe(a)}</div>
                <div className="text-xs text-muted">{ago(a.at.replace(' ', 'T') + 'Z')}</div>
              </div>
            </div>
          )
        })}
      </Card>
      <div className="flex gap-2 rounded-2xl bg-white/70 p-3 text-xs text-muted">
        <ShieldCheck size={16} className="shrink-0 text-sage-600" />
        <div>The server writes these entries itself whenever shared data is read or refused, so they can't be skipped by the app.</div>
      </div>
    </Screen>
  )
}
