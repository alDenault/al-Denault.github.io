import { useNavigate } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import { cx, ErrorBox, Loading, Screen, useApi } from '../components/ui'
import { fmtDate } from '../lib/format'
import { useDemo } from '../App'

const MOODDOT = { good: 'bg-sage-500', okay: 'bg-blush-300', difficult: 'bg-plum-600' }

// All entries, one line per day: date, mood, the two strongest symptoms. Tap for the full entry.
export default function Entries() {
  const { data, error, loading } = useApi('/entries?days=30')
  const { today } = useDemo()
  const nav = useNavigate()
  if (loading && !data) return <Loading />
  if (error) return <div className="p-5"><ErrorBox error={error} /></div>
  const logged = data.filter((e) => !e.missing).length

  return (
    <Screen title="All entries" subtitle={`${logged} of the last 30 days logged`} back="/log">
      <div className="overflow-hidden rounded-2xl bg-white shadow-[0_1px_2px_rgba(74,29,63,0.06)]">
        {data.map((e, i) => {
          const syms = e.missing ? [] : [...e.symptoms].sort((a, b) => b.severity - a.severity)
          return (
            <button key={e.date} onClick={() => nav(`/log/day/${e.date}`)}
              className={cx('flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-blush-50', i > 0 && 'border-t border-blush-100')}>
              <span className={cx('h-2.5 w-2.5 shrink-0 rounded-full', e.missing ? 'border border-dashed border-muted' : MOODDOT[e.mood] || 'bg-blush-200')}
                aria-label={e.mood ? `Mood ${e.mood}` : 'No mood'} />
              <span className="w-24 shrink-0 text-sm font-semibold">{e.date === today ? 'Today' : fmtDate(e.date, { weekday: 'short', month: 'short', day: 'numeric' })}</span>
              <span className={cx('min-w-0 flex-1 truncate text-sm', e.missing ? 'text-muted' : 'text-ink/80')}>
                {e.missing ? 'No entry · add' : syms.length === 0 ? 'No symptoms' : syms.slice(0, 2).map((s) => s.short).join(', ') + (syms.length > 2 ? ` +${syms.length - 2}` : '')}
              </span>
              <ChevronRight size={16} className="shrink-0 text-muted" />
            </button>
          )
        })}
      </div>
    </Screen>
  )
}
