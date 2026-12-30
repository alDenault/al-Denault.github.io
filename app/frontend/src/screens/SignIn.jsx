import { useState } from 'react'
import { ChevronRight, Eye, EyeOff, ShieldCheck } from 'lucide-react'
import { demoLogin, login, signup } from '../api'
import { Avatar, Button, Checkbox, ErrorBox, Label } from '../components/ui'
import PersonaPicker from '../components/PersonaPicker'

// Sign in, create an account, or (demo only) open one of the synthetic personas.
// `invite` (from an invite link) pre-fills the invitee's sign-up and skips the "track my own health" consent.
export default function SignIn({ users = [], onSignedIn, invite, startOn = 'signin', persona, onPersona }) {
  const [tab, setTab] = useState(startOn)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const run = async (fn) => {
    setErr(null); setBusy(true)
    try { onSignedIn(await fn()) } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <div className="no-scrollbar fade-in flex h-full flex-col overflow-y-auto px-6 pb-8 pt-10">
      <div className="flex h-14 w-14 items-center justify-center rounded-3xl bg-plum-700 shadow-lg">
        <svg viewBox="0 0 32 32" className="h-8 w-8"><path d="M8 19c3-7 13-7 16 0" stroke="white" strokeWidth="3" fill="none" strokeLinecap="round" /><circle cx="16" cy="10.5" r="2.6" fill="white" /></svg>
      </div>
      <h1 className="mt-5 font-display text-[30px] font-semibold leading-tight text-plum-900">
        {invite ? `${invite.owner_name.split(' ')[0]} invited you` : 'Welcome to MenoEase'}
      </h1>
      <p className="mt-1.5 text-[15px] text-muted">
        {invite ? 'Create an account or sign in with the email the invite was sent to.' : 'Understand your changing symptoms, and help the people close to you understand them too.'}
      </p>

      <div className="mt-6 grid grid-cols-2 rounded-full bg-blush-100 p-1 text-sm font-semibold">
        {[['signin', 'Sign in'], ['signup', 'Create account']].map(([k, l]) => (
          <button key={k} onClick={() => { setTab(k); setErr(null) }} className={`rounded-full py-2 ${tab === k ? 'bg-white text-plum-800 shadow-sm' : 'text-muted'}`}>{l}</button>
        ))}
      </div>

      {tab === 'signin'
        ? <SignInForm busy={busy} onSubmit={(email, pw) => run(() => login(email, pw))} />
        : <SignUpForm busy={busy} invite={invite} onSubmit={(body) => run(() => signup(body))} />}
      <ErrorBox error={err} />

      {!invite && users.length > 0 && (
        <div className="mt-8">
          {onPersona && <PersonaPicker current={persona} onChoose={onPersona} className="mb-4" />}
          <Label>Or try a demo account</Label>
          <div className="mt-2 space-y-2">
            {users.filter((u) => u.share_status !== 'stopped').map((u) => (
              <button key={u.id} disabled={busy} onClick={() => run(() => demoLogin(u.id))} className="flex w-full items-center gap-3 rounded-2xl bg-white p-3 text-left shadow-sm active:scale-[0.99]">
                <Avatar name={u.name} className="h-9 w-9 text-xs" />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold">{u.name}</div>
                  <div className="text-xs text-muted">{u.role === 'primary' ? 'Tracks her symptoms and shares' : `${u.relationship} · sees what Diane shares`}</div>
                </div>
                <ChevronRight size={18} className="text-muted" />
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="mt-auto flex gap-2 pt-8 text-xs text-muted">
        <ShieldCheck size={16} className="shrink-0 text-sage-600" />
        <div>Passwords are stored only as salted scrypt hashes. Demo accounts hold synthetic data only. MenoEase is not a medical device and does not give medical advice.</div>
      </div>
    </div>
  )
}

export function Field({ label, type = 'text', value, onChange, autoComplete, hint, ...p }) {
  const [show, setShow] = useState(false)
  const pw = type === 'password'
  return (
    <label className="block">
      <span className="text-sm font-medium">{label}</span>
      <div className="relative mt-1">
        <input type={pw && show ? 'text' : type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete}
          className="w-full rounded-xl border border-blush-200 bg-white px-3.5 py-3 text-[15px] outline-none focus:border-plum-500" {...p} />
        {pw && (
          <button type="button" onClick={() => setShow(!show)} aria-label={show ? 'Hide password' : 'Show password'} className="absolute right-3 top-1/2 -translate-y-1/2 text-muted">
            {show ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        )}
      </div>
      {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </label>
  )
}

function SignInForm({ busy, onSubmit }) {
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  return (
    <form className="mt-5 space-y-3" onSubmit={(e) => { e.preventDefault(); onSubmit(email, pw) }}>
      <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="username" />
      <Field label="Password" type="password" value={pw} onChange={setPw} autoComplete="current-password" />
      <Button className="w-full" loading={busy} disabled={!email || !pw || busy}>Sign in</Button>
    </form>
  )
}

function SignUpForm({ busy, invite, onSubmit }) {
  const [name, setName] = useState(invite?.name || '')
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [agree, setAgree] = useState({ terms: false, health: false, advice: false })
  const ok = name.trim() && email && pw.length >= 10 && agree.terms && agree.advice && (invite || agree.health)
  const submit = (e) => {
    e.preventDefault()
    onSubmit({ name, email, password: pw, invite_token: invite?.token, agree_terms: agree.terms, agree_health_data: agree.health, agree_not_medical_advice: agree.advice })
  }
  return (
    <form className="mt-5 space-y-3" onSubmit={submit}>
      <Field label="Your name" value={name} onChange={setName} autoComplete="name" />
      <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="username"
        hint={invite ? `Must be the address the invite went to (${invite.email_hint}).` : null} />
      <Field label="Password" type="password" value={pw} onChange={setPw} autoComplete="new-password" hint="At least 10 characters." />
      <div className="space-y-2 pt-1">
        <Checkbox checked={agree.terms} onChange={(v) => setAgree({ ...agree, terms: v })} label="I agree to the terms and privacy notice"
          hint={invite ? 'You get read-only access to what they choose. Keep it private; they can see when you open it.' : 'Your data is yours: you can export or delete it any time.'} />
        {!invite && (
          <Checkbox checked={agree.health} onChange={(v) => setAgree({ ...agree, health: v })} label="Store my symptom and wellbeing data"
            hint="Needed to keep your log. Nothing is shared with anyone unless you invite them and choose what they see." />
        )}
        <Checkbox checked={agree.advice} onChange={(v) => setAgree({ ...agree, advice: v })} label="I understand MenoEase is not medical advice"
          hint="It explains patterns and general information. For urgent symptoms, call your doctor or emergency services." />
      </div>
      <Button className="w-full" loading={busy} disabled={!ok || busy}>{invite ? 'Create account and accept' : 'Create account'}</Button>
    </form>
  )
}
