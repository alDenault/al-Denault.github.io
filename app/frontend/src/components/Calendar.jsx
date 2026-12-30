import { ChevronLeft, ChevronRight } from 'lucide-react'
import { cx } from './ui'
import { fmtMonth } from '../lib/format'

// Colour for a day cell, by mode. Symptoms use one hue in three strengths (more colour = stronger day), so the
// calendar reads without telling sage from sand. The day sheet always spells the values out in words.
const INTENSITY = { 0: 'bg-sage-50 text-sage-700', 1: 'bg-blush-100 text-plum-900', 2: 'bg-blush-300 text-plum-950', 3: 'bg-plum-600 text-white' }
const MOODC = { good: 'bg-sage-100 text-sage-700', okay: 'bg-blush-100 text-plum-900', difficult: 'bg-plum-300 text-plum-950' }
function sleepC(m) { if (m == null) return null; if (m >= 420) return 'bg-sage-100 text-sage-700'; if (m >= 360) return 'bg-blush-100 text-plum-900'; return 'bg-plum-300 text-plum-950' }
const FLOWC = { spotting: 'bg-blush-100 text-plum-700', light: 'bg-blush-200 text-plum-800', medium: 'bg-plum-300 text-plum-950', heavy: 'bg-plum-600 text-white' }

export function dayClass(day, mode) {
  if (day.future) return 'text-muted/40'
  if (mode === 'symptoms') return day.intensity != null ? INTENSITY[day.intensity] : null
  if (mode === 'mood') return day.mood ? MOODC[day.mood] : null
  if (mode === 'sleep') return sleepC(day.sleep_minutes)
  if (mode === 'cycle') return day.period_flow && day.period_flow !== 'none' ? FLOWC[day.period_flow] : (day.period_flow === 'none' ? 'bg-white text-ink' : null)
  return null
}

export const LEGENDS = {
  symptoms: [['bg-sage-50 border border-sage-100', 'None'], ['bg-blush-100', 'Mild'], ['bg-blush-300', 'Moderate'], ['bg-plum-600', 'Severe'], ['border border-dashed border-blush-300', 'No entry']],
  mood: [['bg-sage-100', 'Good'], ['bg-blush-100', 'Okay'], ['bg-plum-300', 'Difficult'], ['border border-dashed border-blush-300', 'No entry']],
  sleep: [['bg-sage-100', '7h+'], ['bg-blush-100', '6–7h'], ['bg-plum-300', 'Under 6h'], ['border border-dashed border-blush-300', 'Not synced']],
  cycle: [['bg-blush-200', 'Light'], ['bg-plum-300', 'Medium'], ['bg-plum-600', 'Heavy'], ['border border-dashed border-blush-300', 'No entry']],
}

export default function Calendar({ data, mode = 'symptoms', selected, onSelect, onMonth, today }) {
  const cells = [...Array(data.first_weekday).fill(null), ...data.days]
  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <button onClick={() => onMonth(-1)} className="rounded-full p-1.5 hover:bg-blush-100" aria-label="Previous month"><ChevronLeft size={18} /></button>
        <div className="font-semibold">{fmtMonth(data.year, data.month)}</div>
        <button onClick={() => onMonth(1)} className="rounded-full p-1.5 hover:bg-blush-100" aria-label="Next month"><ChevronRight size={18} /></button>
      </div>
      <div className="grid grid-cols-7 gap-1.5 text-center text-xs font-medium text-muted">
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((d, i) => <div key={i}>{d}</div>)}
      </div>
      <div className="mt-1.5 grid grid-cols-7 gap-1.5">
        {cells.map((d, i) => {
          if (!d) return <div key={i} />
          const c = dayClass(d, mode)
          const n = Number(d.date.slice(8))
          return (
            <button key={d.date} disabled={d.future} onClick={() => onSelect?.(d)}
              className={cx('relative flex aspect-square items-center justify-center rounded-lg text-sm font-medium transition',
                c || (d.future ? '' : 'border border-dashed border-blush-300 text-muted'),
                selected === d.date && 'ring-2 ring-plum-700 ring-offset-1',
                d.date === today && 'font-bold')}>
              {n}
              {d.date === today && <span className="absolute bottom-1 h-1 w-1 rounded-full bg-plum-700" />}
            </button>
          )
        })}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
        {LEGENDS[mode].map(([c, l]) => <span key={l} className="flex items-center gap-1"><span className={cx('h-3 w-3 rounded', c)} />{l}</span>)}
      </div>
    </div>
  )
}
