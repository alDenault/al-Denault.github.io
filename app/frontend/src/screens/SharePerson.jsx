import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Eye, Pause, Play, Ban, CalendarClock, History } from 'lucide-react'
import { api } from '../api'
import { AIBadge, AIText, Avatar, Button, Card, ErrorBox, Label, Loading, Screen, Toggle } from '../components/ui'
import { ago } from '../lib/format'
import { useDemo } from '../App'

const HINTS = {
  symptoms: 'Which symptoms and how strong', cycle: 'Period days and flow', sleep: 'Tracked sleep (simulated wearable)',
  heart_rate: 'Resting heart rate', steps: 'Daily steps', mood: 'Your daily mood check-in', notes: 'The free-text notes in your log',
}

// expires_at is the first moment without access (midnight after the last day), so show the day before it.
const lastDay = (ts) => { const d = new Date(ts.slice(0, 10) + 'T12:00:00'); d.setDate(d.getDate() - 1); return d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' }) }

export default function SharePerson() {
  const { id } = useParams()
  const nav = useNavigate()
  const { switchTo, flash, refreshUsers } = useDemo()
  const [data, setData] = useState(null)
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState(null)

  const load = async () => {
    try {
      const d = await api('/share/recipients')
      setData({ person: d.recipients.find((r) => String(r.id) === id), categories: d.categories })
      setPreview(await api(`/share/recipients/${id}/preview`))
    } catch (e) { setError(e) }
  }
  useEffect(() => { load() }, [id])

  if (error) return <ErrorBox error={error} />
  if (!data) return <Loading />
  const p = data.person
  if (!p) return <Screen title="Not found" back="/share" />
  const first = p.name.startsWith('Dr.') ? p.name : p.name.split(' ')[0]

  const patch = async (body, msg) => {
    await api(`/share/recipients/${id}`, { method: 'PATCH', body })
    if (msg) flash(msg)
    refreshUsers(); load()
  }

  return (
    <Screen title={p.name} subtitle={p.relationship} back="/share">
      <Card className="flex items-center gap-3">
        <Avatar name={p.name} className="h-12 w-12" />
        <div className="flex-1">
          <div className="font-semibold">{p.name}</div>
          <div className="text-xs text-muted">{p.status === 'active' ? 'Sharing is on' : p.status === 'paused' ? 'Sharing is paused' : p.status === 'expired' ? 'Access ended' : 'Sharing stopped'}
            {p.last_viewed ? ` · last viewed ${ago(p.last_viewed.replace(' ', 'T') + 'Z')}` : ' · hasn\'t opened it yet'}</div>
        </div>
      </Card>

        <Card>
          <Label>What can {first} see?</Label>
          <div className="mt-1 divide-y divide-blush-100">
            {data.categories.map((c) => (
              <Toggle key={c.key} label={c.label} hint={HINTS[c.key]} checked={p.categories[c.key]} disabled={p.status !== 'active'}
                onChange={(v) => patch({ categories: { [c.key]: v } }, `${c.label} ${v ? 'shared with' : 'hidden from'} ${first}`)} />
            ))}
          </div>
          <div className="mt-2 flex items-center justify-between rounded-xl bg-blush-50 px-3 py-2 text-xs">
            <span className="text-muted">Weekly AI summary</span>
            <select value={p.summary_schedule} onChange={(e) => patch({ summary_schedule: e.target.value }, 'Schedule updated')} className="bg-transparent font-semibold text-plum-700">
              {['Sundays', 'Mondays', 'Fridays', 'Never'].map((s) => <option key={s}>{s}</option>)}
            </select>
          </div>
        </Card>

      {preview && (
        <Card tone="blush">
          <div className="flex items-center justify-between">
            <Label>What {first} sees this week</Label>
            <AIBadge title={preview.generated_by} />
          </div>
          {p.status === 'active' && preview.care_tips?.tips?.length > 0 && (
            <div className="mt-2">
              <div className="text-sm font-semibold text-plum-900">What {first} can do for you today</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">{preview.care_tips.tips.map((t) => <li key={t.key}>{t.text}</li>)}</ul>
            </div>
          )}
          <AIText className="mt-2 text-sm" text={p.status === 'active' ? preview.text : `${first} sees that sharing is paused. Nothing else.`} sources={preview.sources} />
          {switchTo && <Button variant="outline" className="mt-3 w-full" onClick={() => switchTo(p.user_id)}><Eye size={16} /> Open {first}'s view</Button>}
        </Card>
      )}

      <Card>
        <div className="flex items-center gap-2 font-semibold"><CalendarClock size={16} className="text-plum-700" /> Access ends</div>
        <p className="mt-1 text-sm text-muted">
          {p.expires_at ? `${p.status === 'expired' ? 'Access ended after' : 'Access lasts through'} ${lastDay(p.expires_at)}. After that, ${first} sees nothing until you extend it.` : `No end date. ${first} keeps access until you pause or stop it.`}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {[30, 90].map((d) => (
            <Button key={d} variant="soft" className="px-4 py-2" onClick={() => {
              const t = new Date(); t.setDate(t.getDate() + d)
              patch({ expires_at: t.toISOString().slice(0, 10) }, `${first}'s access now ends in ${d} days`)
            }}>{d} days from today</Button>
          ))}
          {p.expires_at && <Button variant="ghost" className="px-4 py-2" onClick={() => patch({ clear_expiry: true }, 'End date removed')}>No end date</Button>}
        </div>
      </Card>

      <button onClick={() => nav(`/share/activity`)} className="flex w-full items-center gap-2 rounded-2xl bg-white/70 p-3 text-left text-sm">
        <History size={16} className="text-plum-700" />
        <span className="flex-1">{p.last_viewed ? `${first} last opened your data ${ago(p.last_viewed.replace(' ', 'T') + 'Z')}` : `${first} hasn't opened anything yet`}</span>
        <span className="font-semibold text-plum-700">Activity</span>
      </button>

      <div className="grid grid-cols-2 gap-2">
        {p.status === 'active' ? (
          <Button variant="soft" onClick={() => patch({ status: 'paused' }, `Sharing with ${first} paused`)}><Pause size={16} /> Pause</Button>
        ) : (
          <Button variant="soft" onClick={() => patch({ status: 'active' }, `Sharing with ${first} resumed`)}><Play size={16} /> Resume</Button>
        )}
        <Button variant="danger" onClick={async () => { await patch({ status: 'stopped' }, `Stopped sharing with ${first}`); nav('/share') }}><Ban size={16} /> Stop sharing</Button>
      </div>
    </Screen>
  )
}
