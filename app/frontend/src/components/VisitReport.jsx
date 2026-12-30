import { AlertTriangle } from 'lucide-react'
import { Label } from './ui'
import { fmtDate, hm, SEVERITY } from '../lib/format'
import { useDemo } from '../App'

// The doctor-visit summary. Used in the owner's visit prep (she prints or emails it).
// Order follows what a clinician reads first: what needs attention, what changed, the questions, then the detail.
// `questionsSlot` replaces the read-only question list with an editable one (visit prep); the printed copy still
// shows the plain list. `collapsible` folds the detail sections on screen (they always print).
export default function VisitReport({ r, questions, showHeader = true, questionsSlot, collapsible = false }) {
  const qs = questions ?? r.questions ?? []
  const { me } = useDemo() || {}
  const name = r.owner_name || me?.name || ''
  return (
    <div className="space-y-5 text-[15px]">
      {showHeader && (
        <div className="border-b border-blush-200 pb-3">
          <div className="font-display text-lg font-semibold text-plum-900">Visit summary · {name}</div>
          <div className="text-sm text-muted">{fmtDate(r.range[0])} – {fmtDate(r.range[1])} · {r.logging.days_logged} of {r.logging.days_total} days logged
            {r.appointment_date ? ` · Appointment ${fmtDate(r.appointment_date)}` : ''}</div>
        </div>
      )}

      {r.flagged.length > 0 && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3">
          <div className="flex items-center gap-1.5 font-semibold text-red-800"><AlertTriangle size={15} /> Worth discussing</div>
          {r.flagged.map((f) => <div key={f.date} className="mt-1 text-red-900">{fmtDate(f.date)}: {f.reason}{f.note ? ` ("${f.note}")` : ''}</div>)}
        </div>
      )}

      {r.changes.length > 0 && (
        <div>
          <Label className="mb-1.5">What changed</Label>
          <ul className="list-disc space-y-1 pl-5">{r.changes.map((c) => <li key={c}>{c}</li>)}</ul>
        </div>
      )}

      {questionsSlot ? (
        <>
          <div className="no-print">{questionsSlot}</div>
          <div className="hidden print:block"><QuestionList qs={qs} /></div>
        </>
      ) : qs.length > 0 && <QuestionList qs={qs} />}

      <Section title="All symptoms" summary={`${r.symptoms.length} symptoms, most often ${r.symptoms[0]?.short.toLowerCase() || '—'}`} collapsible={collapsible}>
        <table className="w-full text-left">
          <thead><tr className="text-xs text-muted"><th className="py-1 font-medium">Symptom</th><th className="font-medium">Days</th><th className="font-medium">Typical</th></tr></thead>
          <tbody>
            {r.symptoms.map((s) => (
              <tr key={s.id} className="border-t border-blush-100">
                <td className="py-1.5">{s.short}{s.episodes ? <span className="text-sm text-muted"> · ~{Math.round(s.episodes / s.days)}/day</span> : null}</td>
                <td>{s.days}</td>
                <td className="text-muted">{SEVERITY[Math.round(s.avg_severity)]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title="Sleep and cycle" summary={`${hm(r.sleep.avg_minutes)} average sleep · last period ${r.cycle.days_since_last_period ?? '—'} days ago`} collapsible={collapsible}>
        <div className="grid grid-cols-3 gap-2 text-center">
          <Stat v={hm(r.sleep.avg_minutes)} k="avg sleep" />
          <Stat v={`${r.sleep.nights_under_6h}`} k="nights under 6h" />
          <Stat v={r.resting_hr_avg ? `${r.resting_hr_avg} bpm` : '—'} k="resting HR" />
        </div>
        <div className="mt-1.5 text-xs text-muted">From a wearable: {r.sleep.nights_tracked} nights tracked, {r.sleep.nights_missing} missing (not filled in).</div>
        <div className="mt-3">Last period started {r.cycle.last_period_start ? `${fmtDate(r.cycle.last_period_start)} (${r.cycle.days_since_last_period} days ago)` : '—'}.
          {r.cycle.cycle_lengths.length > 0 && ` Recent cycle length: ${r.cycle.cycle_lengths.join(', ')} days.`}</div>
      </Section>

      <div className="border-t border-blush-100 pt-2 text-xs text-muted">All numbers are computed directly from {name.split(' ')[0]}'s logs. Questions are prompts for a conversation, not medical advice.</div>
    </div>
  )
}

function QuestionList({ qs }) {
  if (!qs.length) return null
  return (
    <div>
      <Label className="mb-1.5">Questions to ask</Label>
      <ol className="list-decimal space-y-1 pl-5">{qs.map((q) => <li key={q}>{q}</li>)}</ol>
    </div>
  )
}

function Section({ title, summary, collapsible, children }) {
  if (!collapsible) return <div><Label className="mb-1.5">{title}</Label>{children}</div>
  return (
    <details className="group rounded-xl border border-blush-200 px-3 py-2.5 print:border-0 print:p-0" open={false}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2">
        <span><span className="block text-xs font-semibold uppercase tracking-wider text-plum-600">{title}</span><span className="text-sm text-muted">{summary}</span></span>
        <span className="text-sm font-semibold text-plum-700 group-open:hidden">Show</span><span className="hidden text-sm font-semibold text-plum-700 group-open:inline">Hide</span>
      </summary>
      <div className="mt-3">{children}</div>
    </details>
  )
}

const Stat = ({ v, k }) => <div className="rounded-xl bg-blush-50 p-2.5"><div className="font-semibold">{v}</div><div className="text-xs text-muted">{k}</div></div>
