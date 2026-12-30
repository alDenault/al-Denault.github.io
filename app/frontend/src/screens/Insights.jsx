import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { TrendingUp, TrendingDown, Minus, Moon, Activity, Droplets, ChevronRight, List, PenLine, CheckCircle2 } from 'lucide-react'
import Calendar from '../components/Calendar'
import { Button, Card, cx, Disclosure, ErrorBox, Loading, Screen, Segmented, Sheet, useApi } from '../components/ui'
import { addMonth, ago, fmtDate, fmtLong, hm, MOOD, SEVERITY, ym } from '../lib/format'
import { useChat, useDemo } from '../App'

const DAYS = 30   // every number on this tab uses the same window, and says so

// Log: your history and patterns in one place. Calendar first; tap a day for its entry; each pattern is one line
// until you open it.
export default function Log() {
  const { today } = useDemo()
  const nav = useNavigate()
  const openChat = useChat()
  const [[y, m], setYM] = useState(() => { const t = today || new Date().toISOString().slice(0, 10); return [Number(t.slice(0, 4)), Number(t.slice(5, 7))] })
  const [mode, setMode] = useState('symptoms')
  const [selected, setSelected] = useState(null)
  const cal = useApi(`/insights/calendar?month=${ym(y, m)}`)
  const sum = useApi(`/insights/summary?days=${DAYS}`)

  if (sum.error) return <div className="p-5"><ErrorBox error={sum.error} /></div>
  if (!sum.data) return <Loading />
  const s = sum.data
  const wow = Object.fromEntries(s.week_over_week.symptoms.map((w) => [w.name, w]))
  const top = s.top_symptoms[0]
  const topDir = top && wow[top.name]?.direction
  const ns = s.sleep_vs_night_sweats
  const loggedToday = s.logging.logged_today

  return (
    <Screen title="Log" subtitle={`${s.logging.days_logged} of the last ${DAYS} days logged`}>
      {loggedToday ? (
        <button onClick={() => nav(`/log/day/${today}`)} className="flex w-full items-center gap-3 rounded-2xl bg-white px-4 py-3 text-left shadow-[0_1px_2px_rgba(74,29,63,0.06)]">
          <CheckCircle2 size={20} className="text-sage-600" /><span className="flex-1 font-medium">Today is logged</span>
          <span className="flex items-center gap-1 text-sm font-semibold text-plum-700"><PenLine size={15} /> Edit</span>
        </button>
      ) : <Button className="w-full" onClick={() => nav(`/log/day/${today}`)}>Log today</Button>}

      <Card>
        <Segmented className="mb-4" value={mode} onChange={setMode}
          options={[{ value: 'symptoms', label: 'Symptoms' }, { value: 'sleep', label: 'Sleep' }, { value: 'mood', label: 'Mood' }, { value: 'cycle', label: 'Cycle' }]} />
        {cal.data ? (
          <Calendar data={cal.data} mode={mode} today={today} selected={selected}
            onSelect={(d) => setSelected(d.date)} onMonth={(delta) => { setYM(addMonth(y, m, delta)); setSelected(null) }} />
        ) : <Loading />}
        <div className="mt-2 text-xs text-muted">{mode === 'symptoms' ? "Colour shows the day's strongest symptom." : mode === 'sleep' ? 'Sleep from your tracker.' : mode === 'mood' ? 'Your mood check-in.' : 'Logged bleeding.'} Tap a day to see it.</div>
      </Card>

      <div className="pt-1 font-semibold">Patterns <span className="font-normal text-muted">· last {DAYS} days</span></div>

      {top && (
        <Disclosure icon={Activity} title="Symptoms"
          summary={`${top.short} on ${top.days} of ${DAYS} days${topDir === 'up' ? ' · up this week' : topDir === 'down' ? ' · down this week' : ''}`}>
          <div className="space-y-2.5">
            {s.top_symptoms.map((t) => (
              <div key={t.id} className="grid grid-cols-[110px_1fr_40px] items-center gap-3 text-sm">
                <span className="truncate">{t.short}</span>
                <div className="h-2.5 rounded-full bg-blush-100"><div className="h-full rounded-full bg-plum-600" style={{ width: `${(t.days / DAYS) * 100}%` }} /></div>
                <span className="text-right text-muted">{t.days}d</span>
              </div>
            ))}
          </div>
          <div className="mt-4 text-sm font-semibold">This week vs last week</div>
          <div className="mt-1 divide-y divide-blush-100">
            {s.week_over_week.symptoms.map((w) => {
              const Icon = w.direction === 'up' ? TrendingUp : w.direction === 'down' ? TrendingDown : Minus
              return (
                <div key={w.name} className="flex items-center justify-between py-2 text-sm">
                  <span>{w.short}</span>
                  <span className={cx('flex items-center gap-1.5 font-medium', w.direction === 'up' ? 'text-plum-700' : w.direction === 'down' ? 'text-sage-700' : 'text-muted')}>
                    {w.last_week} → {w.this_week} days <Icon size={15} aria-label={w.direction} />
                  </span>
                </div>
              )
            })}
          </div>
          <AskLink onClick={() => openChat(`Why am I having more ${top.short.toLowerCase()}?`)} />
        </Disclosure>
      )}

      <Disclosure icon={Moon} title="Sleep"
        summary={`${hm(s.sleep_window.avg_minutes)} average${ns.enough_data ? ` · ${Math.round(ns.difference)} min less after night sweats` : ''}`}>
        <div className="grid grid-cols-2 gap-3 text-center">
          <Stat v={hm(s.sleep_window.avg_minutes)} k={`average over ${s.sleep_window.nights_tracked} tracked nights`} />
          <Stat v={s.sleep_window.nights_under_6h} k="nights under 6 hours" />
          {ns.enough_data && <>
            <Stat v={hm(ns.avg_with)} k={`after night sweats (${ns.n_with} nights)`} />
            <Stat v={hm(ns.avg_without)} k={`other nights (${ns.n_without})`} />
          </>}
        </div>
        <p className="mt-3 text-sm text-muted">A pattern in your own logs, not proof of a cause. {s.sleep.last_synced ? `${s.sleep.connected || 'Your tracker'} last synced ${ago(s.sleep.last_synced)}; nights it missed are left out.` : 'No tracker nights synced yet.'}</p>
        <AskLink onClick={() => openChat('How did I sleep this week?')} />
      </Disclosure>

      <Disclosure icon={Droplets} title="Cycle"
        summary={s.cycle.last_period_start ? `Last period started ${s.cycle.days_since_last_period} days ago` : 'No periods logged'}>
        <div className="space-y-1.5 text-sm">
          <Row k="Last period started" v={s.cycle.last_period_start ? fmtDate(s.cycle.last_period_start) : '—'} />
          <Row k="Recent cycle lengths" v={s.cycle.cycle_lengths.length ? s.cycle.cycle_lengths.map((c) => `${c} days`).join(', ') : '—'} />
        </div>
      </Disclosure>

      <div className="overflow-hidden rounded-2xl bg-white shadow-[0_1px_2px_rgba(74,29,63,0.06)]">
        <LinkRow icon={List} label="See all entries" onClick={() => nav('/log/entries')} />
      </div>
      <div className="h-16" />

      {selected && <DaySheet date={selected} day={cal.data?.days.find((d) => d.date === selected)} onClose={() => setSelected(null)} />}
    </Screen>
  )
}

function DaySheet({ date, day, onClose }) {
  const nav = useNavigate()
  const e = useApi(`/entries/${date}`)
  const entry = e.data
  return (
    <Sheet title={fmtLong(date)} onClose={onClose}>
      {e.loading && !entry ? <Loading /> : (
        <div className="space-y-1.5 pb-3 text-[15px]">
          {entry ? (
            <>
              {entry.symptoms.length === 0 && <div className="text-muted">No symptoms logged</div>}
              {entry.symptoms.map((x) => <Row key={x.id} k={x.short} v={SEVERITY[x.severity]} />)}
              {entry.mood && <Row k="Mood" v={MOOD[entry.mood]} />}
              {entry.period_flow && entry.period_flow !== 'none' && <Row k="Period" v={entry.period_flow} />}
              {entry.note && <div className="pt-1 text-sm italic text-muted">"{entry.note}"</div>}
            </>
          ) : <div className="text-muted">Nothing logged this day.</div>}
          <div className="border-t border-blush-100 pt-1.5"><Row k="Sleep (tracker)" v={day?.sleep_minutes != null ? hm(day.sleep_minutes) : 'Not synced'} /></div>
          <Button className="mt-3 w-full" onClick={() => nav(`/log/day/${date}`)}>{entry ? 'Edit this day' : 'Add an entry'}</Button>
        </div>
      )}
    </Sheet>
  )
}

const Row = ({ k, v }) => <div className="flex justify-between gap-4"><span className="text-muted">{k}</span><span className="text-right font-medium">{v}</span></div>
const Stat = ({ v, k }) => <div className="rounded-xl bg-blush-50 p-3"><div className="text-xl font-semibold">{v}</div><div className="text-xs text-muted">{k}</div></div>
const AskLink = ({ onClick }) => <button onClick={onClick} className="mt-3 text-sm font-semibold text-plum-700">Ask about this</button>
const LinkRow = ({ icon: Icon, label, onClick, border }) => (
  <button onClick={onClick} className={cx('flex w-full items-center gap-3 px-4 py-3.5 text-left', border && 'border-t border-blush-100')}>
    <Icon size={18} className="text-plum-600" /><span className="flex-1 font-medium">{label}</span><ChevronRight size={18} className="text-muted" />
  </button>
)
