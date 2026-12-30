import { useEffect, useState } from 'react'
import { Copy, Printer, Mail, Plus } from 'lucide-react'
import { api } from '../api'
import VisitReport from '../components/VisitReport'
import { AIBadge, AIText, Button, Card, Checkbox, ErrorBox, Label, Loading, Screen, Segmented } from '../components/ui'
import { fmtDate, hm, SEVERITY } from '../lib/format'
import { useDemo } from '../App'

export default function VisitPrep() {
  const { today, flash, me } = useDemo()
  const defaultAppt = (() => { const d = new Date(today || Date.now()); d.setDate(d.getDate() + 8); return d.toISOString().slice(0, 10) })()
  const [days, setDays] = useState(30)
  const [appt, setAppt] = useState(defaultAppt)
  const [r, setR] = useState(null)
  const [qs, setQs] = useState(null)
  const [own, setOwn] = useState('')
  const [extra, setExtra] = useState([])
  const [error, setError] = useState(null)

  useEffect(() => {
    api(`/share/visit-prep?days=${days}&appointment=${appt}`).then((d) => { setR(d); setQs((q) => q ?? Object.fromEntries(d.questions.map((x, i) => [x, i < 3]))) }).catch(setError)
  }, [days, appt])
  useEffect(() => {                                   // folded report sections always print in full
    const open = () => document.querySelectorAll('.print-area details').forEach((d) => { d.open = true })
    window.addEventListener('beforeprint', open); return () => window.removeEventListener('beforeprint', open)
  }, [])

  if (error) return <ErrorBox error={error} />
  if (!r || !qs) return <Loading />
  const chosen = [...Object.keys(qs).filter((q) => qs[q]), ...extra]

  const text = () => [
    `Visit summary for ${me?.name} (${fmtDate(r.range[0])} to ${fmtDate(r.range[1])}, ${r.logging.days_logged} of ${r.logging.days_total} days logged)`,
    '', 'Symptoms:', ...r.symptoms.map((s) => `- ${s.short}: ${s.days} days, usually ${SEVERITY[Math.round(s.avg_severity)].toLowerCase()}`),
    '', `Sleep: average ${hm(r.sleep.avg_minutes)}, ${r.sleep.nights_under_6h} nights under 6 hours (simulated tracker).`,
    r.cycle.last_period_start ? `Last period started ${fmtDate(r.cycle.last_period_start)}.` : '',
    ...(r.changes.length ? ['', 'What changed:', ...r.changes.map((c) => `- ${c}`)] : []),
    ...(r.flagged.length ? ['', 'Worth discussing:', ...r.flagged.map((f) => `- ${fmtDate(f.date)}: ${f.reason}`)] : []),
    '', 'Questions:', ...chosen.map((q, i) => `${i + 1}. ${q}`),
  ].join('\n')

  // No clinician accounts in the app: she emails or prints the summary herself.
  const email = () => {
    window.location.href = `mailto:?subject=${encodeURIComponent(`Visit summary${appt ? ` for my appointment on ${fmtDate(appt)}` : ''}`)}&body=${encodeURIComponent(text())}`
  }

  return (
    <Screen title="Doctor visit prep" subtitle="Calculated from your logs" back={-1}>
      <Card className="space-y-3">
        <div>
          <Label className="mb-1.5">Appointment date</Label>
          <input type="date" value={appt} onChange={(e) => setAppt(e.target.value)} className="w-full rounded-xl border border-blush-200 px-3 py-2 text-sm" />
        </div>
        <div>
          <Label className="mb-1.5">Cover the last</Label>
          <Segmented value={days} onChange={setDays} options={[{ value: 14, label: '14 days' }, { value: 30, label: '30 days' }, { value: 60, label: '60 days' }]} />
        </div>
      </Card>

      {r.summary && (
        <Card tone="blush" className="no-print">
          <div className="flex items-center justify-between"><Label>AI summary of your logs</Label><AIBadge title={r.generated_by} /></div>
          <AIText className="mt-1.5 text-[15px] text-ink/85" text={r.summary} />
        </Card>
      )}

      <Card className="print-area">
        <VisitReport r={r} questions={chosen} collapsible questionsSlot={(
          <div>
            <Label className="mb-2">Questions to ask <span className="font-normal normal-case tracking-normal text-muted">· tick the ones to bring</span></Label>
            <div className="space-y-2">
              {Object.keys(qs).map((q) => <Checkbox key={q} label={q} checked={qs[q]} onChange={(v) => setQs({ ...qs, [q]: v })} />)}
              {extra.map((q) => <Checkbox key={q} label={q} checked onChange={() => setExtra(extra.filter((x) => x !== q))} />)}
            </div>
            <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (own.trim()) { setExtra([...extra, own.trim()]); setOwn('') } }}>
              <input value={own} onChange={(e) => setOwn(e.target.value)} placeholder="Add your own question" aria-label="Add your own question" className="flex-1 rounded-xl border border-blush-200 px-3 py-2 text-[15px] outline-none focus:border-plum-500" />
              <button className="rounded-xl bg-blush-100 px-3 text-plum-700" aria-label="Add question"><Plus size={16} /></button>
            </form>
          </div>
        )} />
      </Card>

      <div className="no-print grid grid-cols-2 gap-2">
        <Button onClick={async () => { try { await navigator.clipboard.writeText(text()) } catch { /* ignore */ } flash('Summary copied') }}><Copy size={15} /> Copy summary</Button>
        <Button variant="outline" onClick={() => window.print()}><Printer size={15} /> Save as PDF</Button>
      </div>
      <Button variant="soft" className="no-print w-full" onClick={email}><Mail size={15} /> Email to my doctor</Button>
    </Screen>
  )
}
