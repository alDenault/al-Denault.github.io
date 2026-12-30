import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Check, ChevronDown, CheckCircle2, PenLine, HeartPulse } from 'lucide-react'
import { api } from '../api'
import { AIBadge, AIText, Button, Card, cx, ErrorBox, Label, Loading, Segmented, useApi } from '../components/ui'
import { ago, fmtLong } from '../lib/format'
import { useChat, useDemo } from '../App'
import AccountButton, { HEALTH_CHANGED, OPEN_ACCOUNT } from '../components/AccountButton'

// Home answers three things: have I checked in, what is going on with me, what can I try today.
// Charts and numbers live in Log; Home only shows what has a next step.
export default function Home() {
  const { data, error, loading, reload } = useApi('/me/home')
  useEffect(() => {
    window.addEventListener(HEALTH_CHANGED, reload)
    return () => window.removeEventListener(HEALTH_CHANGED, reload)
  }, [reload])
  const nav = useNavigate()
  const openChat = useChat()
  const [why, setWhy] = useState(false)
  if (loading && !data) return <Loading />
  if (error) return <div className="p-5"><ErrorBox error={error} /></div>
  const ins = data.insight

  return (
    <div className="fade-in space-y-5 px-5 pb-28 pt-5">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-sm font-medium text-muted">{fmtLong(data.today)}</div>
          <h1 className="font-display text-[28px] font-semibold text-plum-900">Hello, {data.name}</h1>
        </div>
        <AccountButton />
      </div>

      <HealthBadge glance={data.glance} />

      <CheckIn data={data} onLog={() => nav(`/log/day/${data.today}`)} />

      <Card tone="blush">
        <div className="flex items-center justify-between">
          <Label>Today's insight</Label>
          <AIBadge title={ins.generated_by} />
        </div>
        <h2 className="mt-2 font-display text-[22px] font-semibold leading-snug text-plum-900">{ins.title}</h2>
        {ins.evidence && <div className="mt-1 text-sm text-ink/75">{ins.evidence}</div>}
        {why && <AIText className="mt-3 text-[15px] text-ink/90 fade-in" text={ins.text} sources={ins.sources} />}
        <div className="mt-3 flex items-center gap-4">
          <button onClick={() => setWhy(!why)} aria-expanded={why} className="flex items-center gap-1 text-sm font-semibold text-plum-700">
            {why ? 'Less' : 'Why?'} <ChevronDown size={15} className={cx('transition', why && 'rotate-180')} />
          </button>
          <button onClick={() => openChat(`Tell me more about this: ${ins.title}`)} className="text-sm font-semibold text-plum-700">Ask about this</button>
        </div>
      </Card>

      {data.tips?.length > 0 && (
        <div>
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold">Try this today</span>
            <AIBadge title={(data.tips.find((t) => !/template/i.test(t.generated_by || '')) || data.tips[0]).generated_by} />
          </div>
          <div className="space-y-2">{data.tips.map((t) => <Tip key={t.key} tip={t} today={data.today} />)}</div>
        </div>
      )}
    </div>
  )
}

// Which health data source is connected (Apple Health or Fitbit). SIMULATED for the demo: the sleep, heart rate and
// steps behind it are synthetic. Tapping it opens the account sheet, where the connection is turned on or off.
function HealthBadge({ glance }) {
  const open = () => window.dispatchEvent(new Event(OPEN_ACCOUNT))
  if (!glance?.connected) {
    return (
      <button onClick={open} className="-mt-2 flex items-center gap-1.5 rounded-full border border-dashed border-blush-300 px-3 py-1 text-xs font-medium text-plum-700">
        <HeartPulse size={14} /> Connect Apple Health or Fitbit
      </button>
    )
  }
  return (
    <button onClick={open} className="-mt-2 flex items-center gap-1.5 rounded-full bg-sage-50 px-3 py-1 text-xs font-medium text-sage-700">
      <span className="h-2 w-2 rounded-full bg-sage-600" /> {glance.connected} data connected
      <span className="font-normal text-sage-700/80">· {glance.last_synced ? `synced ${ago(glance.last_synced)}` : 'waiting for first sync'}</span>
    </button>
  )
}

function CheckIn({ data, onLog }) {
  const { flash } = useDemo()
  const [mood, setMood] = useState(data.mood_today)
  const e = data.today_entry
  const n = e?.symptoms?.length || 0
  const logged = `${data.logging.days_logged} of the last ${data.logging.days_total} days logged`

  if (n > 0) {
    return (
      <Card className="flex items-center gap-3">
        <CheckCircle2 size={24} className="shrink-0 text-sage-600" />
        <div className="flex-1">
          <div className="font-semibold">Today is logged</div>
          <div className="text-sm text-muted">{n} symptom{n > 1 ? 's' : ''} · {logged}</div>
        </div>
        <button onClick={onLog} className="flex items-center gap-1 rounded-full px-3 py-2 text-sm font-semibold text-plum-700 hover:bg-blush-50"><PenLine size={15} /> Edit</button>
      </Card>
    )
  }
  const pick = async (m) => {
    setMood(m)
    await api('/me/mood', { method: 'POST', body: { mood: m } })
    flash('Mood saved')
    onLog()
  }
  return (
    <Card>
      <div className="font-semibold">How are you today?</div>
      <div className="mb-3 text-sm text-muted">Pick one, then add any symptoms. About a minute.</div>
      <Segmented value={mood} onChange={pick}
        options={[{ value: 'good', label: 'Good' }, { value: 'okay', label: 'Okay' }, { value: 'difficult', label: 'Difficult' }]} />
      {mood && <Button variant="soft" className="mt-3 w-full" onClick={onLog}>Add today's symptoms</Button>}
      <div className="mt-3 text-xs text-muted">{logged}</div>
    </Card>
  )
}

function Tip({ tip, today }) {
  const nav = useNavigate()
  const key = `menoease.tip.${today}.${tip.key}`
  const [open, setOpen] = useState(false)
  const [tried, setTried] = useState(() => localStorage.getItem(key) === '1')
  const toggle = () => { const v = !tried; setTried(v); v ? localStorage.setItem(key, '1') : localStorage.removeItem(key) }
  return (
    <Card className="py-3">
      <div className="flex items-start gap-3">
        <button onClick={toggle} aria-pressed={tried} aria-label={tried ? 'Marked as tried' : 'Mark as tried'}
          className={cx('mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 transition',
            tried ? 'border-sage-600 bg-sage-600 text-white' : 'border-blush-300 text-transparent hover:border-plum-500')}>
          <Check size={14} strokeWidth={3} />
        </button>
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="min-w-0 flex-1 text-left">
          <div className={cx('font-medium', tried && 'text-muted line-through')}>{tip.title}</div>
          {!open && <div className="text-sm text-plum-700">Learn more</div>}
        </button>
      </div>
      {open && (
        <div className="fade-in pl-9 pt-1">
          <AIText className="text-sm text-ink/85" text={tip.detail} sources={tip.sources} />
          {tip.action && <Button variant="soft" className="mt-2 px-4 py-2" onClick={() => nav(tip.action.to)}>{tip.action.label}</Button>}
        </div>
      )}
    </Card>
  )
}
