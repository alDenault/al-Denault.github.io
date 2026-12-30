import { useEffect, useState } from 'react'
import { Watch, HeartHandshake, Stethoscope, LineChart, Moon, CalendarDays, ShieldCheck } from 'lucide-react'
import { api } from '../api'
import { Button, Checkbox, Chip, ErrorBox, Label, Loading } from '../components/ui'

const STAGES = [
  ['perimenopause', 'Perimenopause', 'Periods are changing, symptoms are starting'],
  ['menopause', 'Menopause', 'About a year since my last period'],
  ['postmenopause', 'Postmenopause', 'More than a year since my last period'],
  ['not_sure', 'Not sure', "That's fine. Logging can help you and your doctor tell"],
]
const GOALS = [
  ['understand_patterns', 'Understand my patterns', LineChart], ['sleep_better', 'Sleep better', Moon],
  ['share_family', 'Help my family understand', HeartHandshake], ['prepare_visit', 'Prepare for a doctor visit', Stethoscope],
  ['track_cycle', 'Track my cycle', CalendarDays],
]

// Three short steps after sign-up: where you are, what you want, what to track. Everything can be changed later.
export default function Onboarding({ me, onDone }) {
  const [step, setStep] = useState(0)
  const [catalog, setCatalog] = useState(null)
  const [p, setP] = useState({ stage: null, birth_year: '', goals: [], focus_symptoms: [], wearable: false })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/catalog').then(setCatalog).catch(setErr) }, [])
  const toggle = (key, v) => setP({ ...p, [key]: p[key].includes(v) ? p[key].filter((x) => x !== v) : [...p[key], v] })

  const finish = async () => {
    setBusy(true); setErr(null)
    try {
      await api('/me/profile', { method: 'PUT', body: { ...p, birth_year: p.birth_year ? Number(p.birth_year) : null } })
      onDone()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const common = catalog ? catalog.categories.flatMap((c) => c.symptoms).filter((s) => s.common) : []

  return (
    <div className="no-scrollbar fade-in flex h-full flex-col overflow-y-auto px-6 pb-8 pt-8">
      <div className="flex gap-1.5">{[0, 1, 2].map((i) => <div key={i} className={`h-1.5 flex-1 rounded-full ${i <= step ? 'bg-plum-700' : 'bg-blush-200'}`} />)}</div>
      <div className="mt-6 text-sm font-medium text-muted">Hi {me.name.split(' ')[0]}, let's set things up</div>

      {step === 0 && (
        <>
          <h1 className="mt-1 font-display text-[26px] font-semibold text-plum-900">Where are you right now?</h1>
          <div className="mt-4 space-y-2">
            {STAGES.map(([k, l, h]) => <Checkbox key={k} checked={p.stage === k} onChange={() => setP({ ...p, stage: k })} label={l} hint={h} />)}
          </div>
          <label className="mt-4 block">
            <span className="text-sm font-medium">Year you were born <span className="text-muted">(optional)</span></span>
            <input inputMode="numeric" maxLength={4} value={p.birth_year} onChange={(e) => setP({ ...p, birth_year: e.target.value.replace(/\D/g, '') })}
              className="mt-1 w-full rounded-xl border border-blush-200 bg-white px-3.5 py-3 text-[15px] outline-none focus:border-plum-500" placeholder="e.g. 1977" />
          </label>
        </>
      )}

      {step === 1 && (
        <>
          <h1 className="mt-1 font-display text-[26px] font-semibold text-plum-900">What would help most?</h1>
          <p className="mt-1 text-sm text-muted">Pick any. This shapes your Home tips.</p>
          <div className="mt-4 space-y-2">
            {GOALS.map(([k, l, Icon]) => (
              <button key={k} onClick={() => toggle('goals', k)} className={`flex w-full items-center gap-3 rounded-xl border px-3.5 py-3 text-left text-sm font-medium ${p.goals.includes(k) ? 'border-plum-500 bg-blush-50' : 'border-blush-200 bg-white'}`}>
                <Icon size={18} className="text-plum-700" /> {l}
              </button>
            ))}
          </div>
        </>
      )}

      {step === 2 && (
        <>
          <h1 className="mt-1 font-display text-[26px] font-semibold text-plum-900">What do you want to keep an eye on?</h1>
          <p className="mt-1 text-sm text-muted">These come first when you log. You can log any of the 50 symptoms.</p>
          {!catalog ? <Loading /> : (
            <div className="mt-4 flex flex-wrap gap-2">
              {common.map((s) => <Chip key={s.id} active={p.focus_symptoms.includes(s.id)} onClick={() => toggle('focus_symptoms', s.id)}>{s.short}</Chip>)}
            </div>
          )}
          <Label className="mt-6">Sleep and activity</Label>
          <div className="mt-2">
            <Checkbox checked={p.wearable} onChange={(v) => setP({ ...p, wearable: v })} label={<span className="flex items-center gap-1.5"><Watch size={15} /> Connect a fitness tracker</span>}
              hint="Simulated in this prototype. Sleep, heart rate and steps would come from the tracker's API." />
          </div>
          <div className="mt-4 flex gap-2 rounded-2xl bg-white/70 p-3 text-xs text-muted">
            <ShieldCheck size={16} className="shrink-0 text-sage-600" />
            <div>Only you can see your log. Nobody sees anything unless you invite them from Share and choose what they see.</div>
          </div>
        </>
      )}

      <ErrorBox error={err} />
      <div className="mt-auto flex gap-2 pt-8">
        {step > 0 && <Button variant="soft" onClick={() => setStep(step - 1)}>Back</Button>}
        {step < 2
          ? <Button className="flex-1" disabled={step === 0 && !p.stage} onClick={() => setStep(step + 1)}>Continue</Button>
          : <Button className="flex-1" loading={busy} disabled={busy} onClick={finish}>Start using MenoEase</Button>}
      </div>
      {step < 2 && <button onClick={finish} className="mt-3 text-center text-sm font-medium text-muted">Skip for now</button>}
    </div>
  )
}
