import { useNavigate } from 'react-router-dom'
import { ChevronRight, HeartHandshake, Sparkles, ShieldCheck, CheckCircle2, PauseCircle } from 'lucide-react'
import { Avatar, Card, Empty, ErrorBox, Loading, useApi } from '../components/ui'
import { ago, fmtDate } from '../lib/format'
import AccountButton from '../components/AccountButton'
import { useDemo } from '../App'

export default function SharedWithYou() {
  const nav = useNavigate()
  const { data, error, loading } = useApi('/shared')
  const { mode } = useDemo()
  if (loading && !data) return <Loading />
  if (error) return <div className="p-5"><ErrorBox error={error} /></div>

  return (
    <div className="fade-in space-y-4 px-5 pb-6 pt-5">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted">Hi {data.viewer.name.split(' ')[0]}</div>
          <h1 className="font-display text-[28px] font-semibold text-plum-900">Sharing With You</h1>
        </div>
        <AccountButton />
      </div>

      <Card tone="blush" className="flex items-center gap-3">
        <div className="rounded-full bg-white p-2.5 text-plum-700"><HeartHandshake size={22} /></div>
        <div>
          <div className="font-semibold text-plum-900">A little closer to their wellbeing</div>
          <div className="text-xs text-muted">See what your loved ones choose to share, and simple ways to help.</div>
        </div>
      </Card>

      <div className="flex items-center justify-between">
        <div className="font-semibold">Sharing with you</div>
        <span className="text-xs text-muted">{data.people.length} {data.people.length === 1 ? 'person' : 'people'}</span>
      </div>

      {data.people.length === 0 && <Empty icon={HeartHandshake} title="Nothing shared with you">When someone shares with you, it shows up here.</Empty>}

      {data.people.map((p) => (
        <button key={p.owner_id} className="block w-full text-left" onClick={() => nav(`/shared/log?o=${encodeURIComponent(p.owner_id)}`)}>
          <Card className="flex items-start gap-3 hover:shadow-md">
            <Avatar name={p.name} />
            <div className="min-w-0 flex-1">
              <div className="font-semibold">{p.name}</div>
              <div className="text-xs text-muted">{p.relationship_to_you}{p.last_synced ? ` · synced ${ago(p.last_synced)}` : ''}</div>
              {p.status === 'paused' || p.status === 'expired' ? (
                <div className="mt-1.5 flex items-center gap-1 text-xs font-semibold text-sand-700"><PauseCircle size={13} /> {p.status === 'paused' ? `Sharing paused by ${p.name.split(' ')[0]}` : 'Access has ended'}</div>
              ) : (
                <>
                  <div className="mt-1 text-xs text-muted">{p.categories.join(', ')}</div>
                  <div className="mt-1.5 flex items-center gap-1 text-xs font-semibold text-plum-700"><Sparkles size={13} /> Ideas for how you can help today</div>
                  {p.last_entry && <div className="mt-0.5 flex items-center gap-1 text-xs text-sage-700"><CheckCircle2 size={13} /> Last logged · {fmtDate(p.last_entry, { month: 'short', day: 'numeric' })}</div>}
                </>
              )}
            </div>
            <ChevronRight size={18} className="mt-2 text-muted" />
          </Card>
        </button>
      ))}

      <div className="flex gap-2 rounded-2xl bg-white/70 p-3 text-xs text-muted">
        <ShieldCheck size={16} className="shrink-0 text-sage-600" />
        <div><span className="font-semibold text-ink">Shared by choice. Private by default.</span> Each person controls what you can see and can stop sharing at any time. Only shared data appears here.</div>
      </div>
    </div>
  )
}
