import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { PauseCircle, Lock } from 'lucide-react'
import Calendar from '../components/Calendar'
import { AIBadge, AIText, Card, Empty, ErrorBox, Label, Loading, Screen, Segmented, useApi } from '../components/ui'
import { addMonth, fmtLong, hm, MOOD, SEVERITY, SLEEPQ, ym } from '../lib/format'
import { useDemo } from '../App'

const MODES = [['symptoms', 'Symptoms'], ['cycle', 'Cycle'], ['sleep', 'Sleep'], ['mood', 'Mood']]

export default function SharedJournal() {
  const { today, me } = useDemo()
  const [[y, m], setYM] = useState(() => [Number(today.slice(0, 4)), Number(today.slice(5, 7))])
  const [params] = useSearchParams()
  const owner = encodeURIComponent(params.get('o') || 'u_diane')
  const summary = useApi(`/shared/${owner}/summary`)
  const who = summary.data?.owner_name?.split(' ')[0] || 'Their'
  const allowed = summary.data?.allowed || []
  const modes = MODES.filter(([k]) => allowed.includes(k))
  const [mode, setMode] = useState(null)
  const [selected, setSelected] = useState(null)
  useEffect(() => { if (modes.length && !modes.find(([k]) => k === mode)) setMode(modes[0][0]) }, [summary.data])
  const cal = useApi(summary.data?.status === 'active' && allowed.length ? `/shared/${owner}/calendar?month=${ym(y, m)}` : null)
  const day = useApi(selected ? `/shared/${owner}/day/${selected}` : null)

  if (summary.error) return <Screen title="Shared log" back="/shared"><ErrorBox error={summary.error} /></Screen>
  if (!summary.data) return <Loading />
  const s = summary.data

  if (s.status === 'paused' || s.status === 'expired') {
    return <Screen title={`${who}'s log`} back="/shared"><Empty icon={PauseCircle} title={s.status === 'paused' ? `${who} paused sharing` : 'Your access has ended'}>
      {s.status === 'paused' ? "You'll see updates again when sharing is turned back on. Nothing else is visible while it's paused." : `${who} set an end date for sharing. Nothing is visible unless ${who} extends it.`}</Empty></Screen>
  }

  return (
    <Screen title={`${who}'s log`} subtitle={`Shared with you: ${s.allowed_labels.join(', ') || 'nothing yet'}`} back="/shared">
      {s.care_tips?.tips?.length > 0 && <CareTips tips={s.care_tips} owner={owner} who={who} />}
      {s.summary && (
        <Card tone="blush">
          <div className="flex items-center justify-between">
            <Label>This week's summary</Label>
            <AIBadge title={s.summary.generated_by} />
          </div>
          <AIText className="mt-2 text-sm" text={s.summary.text} sources={s.summary.sources} />
          <div className="mt-2 text-xs text-muted">Written only from what {who} shares with you. It describes patterns, not diagnoses.</div>
        </Card>
      )}

      {modes.length > 0 && mode && cal.data ? (
        <Card>
          {modes.length > 1 && <Segmented className="mb-4" value={mode} onChange={setMode} options={modes.map(([value, label]) => ({ value, label }))} />}
          <Calendar data={cal.data} mode={mode} today={today} selected={selected}
            onSelect={(d) => setSelected(d.date === selected ? null : d.date)} onMonth={(delta) => { setYM(addMonth(y, m, delta)); setSelected(null) }} />
          <div className="mt-2 text-xs text-muted">
            {mode === 'symptoms' ? `Colour shows ${who}'s overall symptom rating, not a clinical severity score.` : `Only categories ${who} shares appear here.`}
          </div>
        </Card>
      ) : modes.length > 0 ? <Loading /> : null}

      {selected && day.data && (
        <Card className="fade-in">
          <div className="flex items-center justify-between">
            <div className="font-semibold">{fmtLong(selected)}</div>
          </div>
          <div className="mt-2 space-y-1.5 text-sm">
            {day.data.missing && day.data.sleep_minutes == null && <div className="text-muted">No entry this day.</div>}
            {day.data.symptoms?.map((x) => <Row key={x.name} k={x.short} v={`${SEVERITY[x.severity]}${x.episodes ? ` · ${x.episodes} episodes` : ''}`} />)}
            {day.data.symptoms && day.data.symptoms.length === 0 && <Row k="Symptoms" v="None reported" />}
            {day.data.mood && <Row k="Mood" v={MOOD[day.data.mood]} />}
            {day.data.sleep_minutes != null && <Row k="Sleep (tracker)" v={hm(day.data.sleep_minutes)} />}
            {day.data.sleep_quality && <Row k="Sleep felt" v={SLEEPQ[day.data.sleep_quality]} />}
            {day.data.period_flow && day.data.period_flow !== 'none' && <Row k="Period" v={day.data.period_flow} />}
            {day.data.resting_hr != null && <Row k="Resting HR" v={`${day.data.resting_hr} bpm`} />}
            {day.data.steps != null && <Row k="Steps" v={day.data.steps.toLocaleString()} />}
            {day.data.note && <div className="pt-1 text-xs italic text-muted">"{day.data.note}"</div>}
          </div>
        </Card>
      )}

      <div className="flex items-start gap-2 rounded-2xl bg-white/70 p-3 text-xs text-muted">
        <Lock size={14} className="mt-0.5 shrink-0" />
        <div>{me?.name.split(' ')[0]}, you're seeing a read-only view. {who} chooses each category and can pause or stop sharing at any time. Each time you open this, {who} can see it in their sharing activity.</div>
      </div>
    </Screen>
  )
}

const Row = ({ k, v }) => <div className="flex justify-between gap-4"><span className="text-muted">{k}</span><span className="text-right font-medium capitalize">{v}</span></div>

// "What you can do for her today": 3-5 small, kind actions from what she shares, ticked off on this device.
function CareTips({ tips, owner, who }) {
  const key = `menoease.tips.${owner}.${tips.date}`
  const [done, setDone] = useState(() => JSON.parse(localStorage.getItem(key) || '[]'))
  const toggle = (k) => {
    const next = done.includes(k) ? done.filter((x) => x !== k) : [...done, k]
    setDone(next); localStorage.setItem(key, JSON.stringify(next))
  }
  const n = tips.tips.filter((t) => done.includes(t.key)).length
  return (
    <Card>
      <div className="flex items-center justify-between">
        <Label>What you can do for {who === 'Their' ? 'them' : 'her'} today</Label>
        <AIBadge title={tips.generated_by} />
      </div>
      <div className="mt-2 space-y-1">
        {tips.tips.map((t) => (
          <label key={t.key} className="flex cursor-pointer items-start gap-3 rounded-xl px-1 py-2 hover:bg-blush-50">
            <input type="checkbox" className="mt-1 h-5 w-5 shrink-0 accent-plum-700" checked={done.includes(t.key)} onChange={() => toggle(t.key)} />
            <div className="min-w-0">
              <div className={done.includes(t.key) ? 'text-[15px] text-muted line-through' : 'text-[15px]'}>{t.text}</div>
              {t.why && <div className="text-xs text-muted">{t.why}</div>}
            </div>
          </label>
        ))}
      </div>
      <div className="mt-1 text-xs text-muted">{n ? `${n} of ${tips.tips.length} done today. ` : ''}Ideas from what {who === 'Their' ? 'they share' : `${who} shares`} with you. Not medical advice.</div>
    </Card>
  )
}
