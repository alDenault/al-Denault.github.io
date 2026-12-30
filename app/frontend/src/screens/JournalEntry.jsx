import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { X, Search, AlertTriangle, CheckCircle2 } from 'lucide-react'
import { api } from '../api'
import { Button, Card, Chip, cx, ErrorBox, Label, Loading, Segmented } from '../components/ui'
import { FLOW, fmtDate, MOOD, SEVERITY, SLEEPQ } from '../lib/format'
import { useDemo } from '../App'

// Plain-language names for the taxonomy's body-system groups (the data keeps the clinical names).
const CAT = { 'Nervous system': 'Heat, head and nerves', Others: 'Sleep and energy', 'Mind and cognition': 'Thinking and memory',
  'Mood and sense of self': 'Mood', 'Musculoskeletal system': 'Joints and muscles', 'Menstrual cycle or genitourinary system': 'Periods and bladder',
  'Digestive system': 'Digestion', 'Skin and hair': 'Skin and hair' }
const STEPS = ['What have you noticed?', 'Anything else?']

export default function JournalEntry() {
  const { date } = useParams()
  const nav = useNavigate()
  const { flash, today } = useDemo()
  const [catalog, setCatalog] = useState(null)
  const [step, setStep] = useState(0)
  const [sel, setSel] = useState({})               // symptom_id -> {severity, episodes}
  const [ctx, setCtx] = useState({ mood: null, sleep_quality: null, period_flow: 'none', triggers: [], note: '' })
  const [query, setQuery] = useState('')
  const [showAll, setShowAll] = useState(false)
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [result, setResult] = useState(null)
  const [usual, setUsual] = useState([])          // her most logged symptoms, shown first
  const [more, setMore] = useState(false)

  useEffect(() => {
    api('/catalog').then(setCatalog).catch(setError)
    api('/insights/summary?days=30').then((d) => setUsual(d.top_symptoms.slice(0, 8).map((t) => t.id))).catch(() => {})
    api(`/entries/${date}`).then((e) => {
      setSel(Object.fromEntries(e.symptoms.map((s) => [s.id, { severity: s.severity, episodes: s.episodes }])))
      setCtx({ mood: e.mood, sleep_quality: e.sleep_quality, period_flow: e.period_flow || 'none', triggers: e.triggers, note: e.note || '' })
    }).catch(() => {})
  }, [date])

  const byId = useMemo(() => {
    const m = {}
    catalog?.categories.forEach((c) => c.symptoms.forEach((s) => { m[s.id] = s }))
    return m
  }, [catalog])

  if (error) return <div className="p-5"><ErrorBox error={error} /></div>
  if (!catalog) return <Loading />

  const ids = Object.keys(sel).map(Number)
  const toggle = (id) => setSel((s) => { const n = { ...s }; if (n[id]) delete n[id]; else n[id] = { severity: 2, episodes: null }; return n })
  const save = async () => {
    setSaving(true)
    try {
      const r = await api(`/entries/${date}`, { method: 'PUT', body: {
        symptoms: ids.map((id) => ({ symptom_id: id, severity: sel[id].severity, episodes: sel[id].episodes })),
        mood: ctx.mood, sleep_quality: ctx.sleep_quality, period_flow: ctx.period_flow, triggers: ctx.triggers, note: ctx.note || null } })
      setResult(r)
      if (!r.escalation) { flash('Entry saved'); nav(-1) }
    } catch (e) { setError(e) } finally { setSaving(false) }
  }

  if (result?.escalation) {
    return (
      <div className="fade-in space-y-4 p-5 pt-10">
        <div className="flex items-center gap-2 text-plum-900"><CheckCircle2 className="text-sage-600" /> <span className="font-semibold">Entry saved</span></div>
        <Card className="border border-red-200 bg-red-50">
          <div className="flex items-center gap-2 font-semibold text-red-800"><AlertTriangle size={18} /> Something in this entry needs attention</div>
          <p className="mt-2 text-sm text-red-900">{result.escalation}</p>
          <p className="mt-2 text-xs text-red-800/80">Matched safety rule: {result.red_flags.map((f) => f.name).join(', ')}. This is a fixed rule, not AI.</p>
        </Card>
        <Button className="w-full" onClick={() => nav('/share/visit')}>Prepare for a doctor visit</Button>
        <Button variant="ghost" className="w-full" onClick={() => nav('/log')}>Back to Log</Button>
      </div>
    )
  }

  const q = query.trim().toLowerCase()
  const usualIds = usual.length ? usual : catalog.categories.flatMap((c) => c.symptoms.filter((x) => x.common).map((x) => x.id)).slice(0, 8)
  const usualList = usualIds.map((id) => byId[id]).filter(Boolean)
  const cats = catalog.categories.map((c) => ({ ...c, symptoms: c.symptoms.filter((s) => (q ? s.name.toLowerCase().includes(q) : !usualIds.includes(s.id))) }))
    .filter((c) => c.symptoms.length)
  const hasMore = ctx.triggers.length > 0 || ctx.period_flow !== 'none' || !!ctx.note
  const total = catalog.categories.reduce((n, c) => n + c.symptoms.length, 0)

  return (
    <div className="fade-in flex min-h-full flex-col">
      <div className="sticky top-0 z-10 bg-blush-50/95 px-5 pb-3 pt-3 backdrop-blur">
        <div className="flex items-center justify-between text-sm text-muted">
          <button onClick={() => nav(-1)} className="-ml-2 flex items-center gap-1 rounded-full p-2 hover:bg-blush-100"><X size={18} /> Close</button>
          <span>{fmtDate(date)}{date === today ? ' · Today' : ''}</span>
        </div>
        <div className="mt-1 grid grid-cols-2 gap-1.5">
          {STEPS.map((_, i) => <div key={i} className={cx('h-1 rounded-full', i <= step ? 'bg-plum-700' : 'bg-blush-200')} />)}
        </div>
        <h1 className="mt-3 font-display text-2xl font-semibold text-plum-900">{STEPS[step]}</h1>
        {step === 1 && <div className="text-sm text-muted">Optional. Save any time.</div>}
      </div>

      <div className="flex-1 space-y-5 px-5 pb-28">
        {step === 0 && (
          <>
            <div className="relative">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Search ${total} symptoms`} aria-label="Search symptoms"
                className="w-full rounded-full border border-blush-200 bg-white py-2.5 pl-9 pr-4 text-[15px] outline-none focus:border-plum-500" />
            </div>
            {!q && (
              <div>
                <Label className="mb-2">Your usual symptoms</Label>
                <div className="flex flex-wrap gap-2">
                  {usualList.map((s) => <Chip key={s.id} active={!!sel[s.id]} onClick={() => toggle(s.id)}>{s.short}</Chip>)}
                </div>
              </div>
            )}
            {(q || showAll) && cats.map((c) => (
              <div key={c.name}>
                <Label className="mb-2">{CAT[c.name] || c.name}</Label>
                <div className="flex flex-wrap gap-2">
                  {c.symptoms.map((s) => <Chip key={s.id} active={!!sel[s.id]} onClick={() => toggle(s.id)}>{s.short}</Chip>)}
                </div>
              </div>
            ))}
            {!q && (
              <button onClick={() => setShowAll(!showAll)} className="text-sm font-semibold text-plum-700">
                {showAll ? 'Show fewer' : `Show all ${total} symptoms`}
              </button>
            )}

            {ids.length > 0 && (
              <div className="space-y-2">
                <Label>How strong?</Label>
                {ids.map((id) => (
                  <Card key={id} className="py-3">
                    <div className="mb-2 flex items-center justify-between text-[15px] font-semibold">{byId[id]?.short}
                      <button onClick={() => toggle(id)} className="text-sm font-medium text-muted hover:text-plum-700" aria-label={`Remove ${byId[id]?.short}`}>Remove</button>
                    </div>
                    <Segmented value={sel[id].severity} onChange={(v) => setSel({ ...sel, [id]: { ...sel[id], severity: v } })}
                      options={[1, 2, 3].map((v) => ({ value: v, label: SEVERITY[v] }))} />
                    {byId[id]?.name.startsWith('Hot flashes') && (
                      <div className="mt-3">
                        <div className="mb-1.5 text-sm text-muted">How many today?</div>
                        <div className="flex gap-2">
                          {[[2, '1–2'], [4, '3–5'], [7, '6–9'], [10, '10+']].map(([v, l]) => (
                            <Chip key={v} active={sel[id].episodes === v} onClick={() => setSel({ ...sel, [id]: { ...sel[id], episodes: v } })}>{l}</Chip>
                          ))}
                        </div>
                      </div>
                    )}
                  </Card>
                ))}
              </div>
            )}
          </>
        )}

        {step === 1 && (
          <>
            <div>
              <div className="mb-2 font-semibold">Mood</div>
              <Segmented value={ctx.mood} onChange={(v) => setCtx({ ...ctx, mood: v })}
                options={Object.entries(MOOD).map(([value, label]) => ({ value, label }))} />
            </div>
            <div>
              <div className="mb-2 font-semibold">Sleep last night</div>
              <Segmented value={ctx.sleep_quality} onChange={(v) => setCtx({ ...ctx, sleep_quality: v })}
                options={Object.entries(SLEEPQ).map(([value, label]) => ({ value, label }))} />
            </div>
            {!(more || hasMore) ? (
              <button onClick={() => setMore(true)} className="text-sm font-semibold text-plum-700">Add triggers, period or a note</button>
            ) : (
              <div className="space-y-5 fade-in">
                <div>
                  <div className="font-semibold">Anything different today?</div>
                  <div className="mb-2 text-sm text-muted">Context, not proven causes.</div>
                  <div className="flex flex-wrap gap-2">
                    {catalog.triggers.map((t) => (
                      <Chip key={t} active={ctx.triggers.includes(t)}
                        onClick={() => setCtx({ ...ctx, triggers: ctx.triggers.includes(t) ? ctx.triggers.filter((x) => x !== t) : [...ctx.triggers, t] })}>{t}</Chip>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="mb-2 font-semibold">Period</div>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(FLOW).map(([v, l]) => <Chip key={v} active={ctx.period_flow === v} onClick={() => setCtx({ ...ctx, period_flow: v })}>{l}</Chip>)}
                  </div>
                </div>
                <div>
                  <div className="font-semibold">Note</div>
                  <textarea value={ctx.note} onChange={(e) => setCtx({ ...ctx, note: e.target.value })} rows={3} maxLength={1000} aria-label="Note"
                    placeholder="Woke twice overnight. Felt tired by the afternoon."
                    className="mt-2 w-full resize-none rounded-xl border border-blush-200 bg-white p-3 text-[15px] outline-none focus:border-plum-500" />
                  <div className="text-xs text-muted">Private. Only people you allow to see notes can read them.</div>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      <div className="sticky bottom-0 flex gap-2 border-t border-blush-200 bg-white/95 px-5 py-3 backdrop-blur">
        {step > 0 && <Button variant="outline" onClick={() => setStep(0)}>Back</Button>}
        {step === 0 ? (
          <Button className="flex-1" onClick={() => setStep(1)}>
            {ids.length ? `Continue with ${ids.length} symptom${ids.length > 1 ? 's' : ''}` : 'No symptoms today · continue'}
          </Button>
        ) : <Button className="flex-1" loading={saving} onClick={save}>Save entry</Button>}
      </div>
    </div>
  )
}

