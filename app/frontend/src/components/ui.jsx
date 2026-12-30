import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, Sparkles, ExternalLink, Loader2, X, ChevronDown } from 'lucide-react'
import { api } from '../api'

export const cx = (...c) => c.filter(Boolean).join(' ')

// Fetch helper: const { data, error, loading, reload } = useApi('/me/home')
export function useApi(path, deps = []) {
  const [state, set] = useState({ data: null, error: null, loading: true })
  const load = () => {
    if (!path) return
    set((s) => ({ ...s, loading: true }))
    api(path).then((data) => set({ data, error: null, loading: false })).catch((error) => set({ data: null, error, loading: false }))
  }
  useEffect(load, [path, ...deps])
  return { ...state, reload: load }
}

export function Screen({ title, subtitle, back, right, children, className }) {
  const nav = useNavigate()
  return (
    <div className={cx('fade-in min-h-full pb-6', className)}>
      {(title || back) && (
        <div className="sticky top-0 z-10 bg-blush-50/95 backdrop-blur px-5 pt-3 pb-3 flex items-center gap-2 border-b border-blush-200/60">
          {back && (
            <button onClick={() => (typeof back === 'function' ? back() : typeof back === 'string' ? nav(back) : nav(-1))} className="-ml-2 p-2 rounded-full hover:bg-blush-100" aria-label="Back">
              <ArrowLeft size={20} />
            </button>
          )}
          <div className="flex-1 min-w-0">
            <h1 className="text-[17px] font-semibold truncate">{title}</h1>
            {subtitle && <p className="text-xs text-muted truncate">{subtitle}</p>}
          </div>
          {right}
        </div>
      )}
      <div className="px-5 pt-4 space-y-4">{children}</div>
    </div>
  )
}

export function Card({ className, children, tone = 'white', ...p }) {
  const tones = { white: 'bg-white', blush: 'bg-blush-100', plum: 'bg-plum-700 text-white', sage: 'bg-sage-50' }
  return <div className={cx('rounded-2xl p-4 shadow-[0_1px_2px_rgba(74,29,63,0.06)]', tones[tone], className)} {...p}>{children}</div>
}

export function Button({ variant = 'primary', className, children, loading, ...p }) {
  const v = {
    primary: 'bg-plum-700 text-white hover:bg-plum-800 disabled:bg-plum-300',
    outline: 'border border-plum-700 text-plum-700 bg-white hover:bg-blush-50',
    ghost: 'text-plum-700 hover:bg-blush-100',
    soft: 'bg-blush-100 text-plum-800 hover:bg-blush-200',
    danger: 'border border-red-300 text-red-700 bg-white hover:bg-red-50',
  }
  return (
    <button className={cx('inline-flex items-center justify-center gap-2 rounded-full px-5 py-3 text-sm font-semibold transition disabled:cursor-not-allowed', v[variant], className)} {...p}>
      {loading && <Loader2 size={16} className="animate-spin" />}
      {children}
    </button>
  )
}

export function Chip({ active, onClick, children, className }) {
  return (
    <button type="button" onClick={onClick}
      className={cx('rounded-full px-3.5 py-1.5 text-sm font-medium border transition',
        active ? 'bg-plum-700 border-plum-700 text-white' : 'bg-white border-blush-300 text-ink hover:border-plum-500', className)}>
      {children}
    </button>
  )
}

export function Segmented({ options, value, onChange, className }) {
  return (
    <div className={cx('grid gap-1 rounded-full bg-blush-100 p-1', className)} style={{ gridTemplateColumns: `repeat(${options.length}, 1fr)` }}>
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)}
          className={cx('rounded-full py-2 text-sm font-medium transition', value === o.value ? 'bg-plum-700 text-white shadow' : 'text-ink/80 hover:bg-white/60')}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Toggle({ checked, onChange, label, hint, disabled }) {
  return (
    <label className={cx('flex items-center gap-3 py-2.5', disabled ? 'opacity-50' : 'cursor-pointer')}>
      <div className="flex-1">
        <div className="text-sm font-medium">{label}</div>
        {hint && <div className="text-xs text-muted">{hint}</div>}
      </div>
      <button type="button" role="switch" aria-checked={checked} disabled={disabled} onClick={() => onChange(!checked)}
        className={cx('relative h-6 w-11 rounded-full transition', checked ? 'bg-plum-700' : 'bg-blush-300')}>
        <span className={cx('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition', checked ? 'left-[22px]' : 'left-0.5')} />
      </button>
    </label>
  )
}

export function Checkbox({ checked, onChange, label, hint, disabled }) {
  return (
    <label className={cx('flex items-start gap-3 rounded-xl border px-3.5 py-3 transition', disabled ? 'opacity-50' : 'cursor-pointer',
      checked ? 'border-plum-500 bg-blush-50' : 'border-blush-200 bg-white')}>
      <input type="checkbox" className="mt-0.5 h-4 w-4 accent-plum-700" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <div className="flex-1">
        <div className="text-sm font-medium">{label}</div>
        {hint && <div className="text-xs text-muted mt-0.5">{hint}</div>}
      </div>
    </label>
  )
}

export function Label({ children, className }) {
  return <div className={cx('text-xs font-semibold uppercase tracking-wider text-plum-600', className)}>{children}</div>
}

// AI-written text is marked with one small sparkle. The demo caveats live in the presenter panel, not on every card.
export function AIBadge({ title }) {
  // Agent text shows a sparkle; template text (no API key, or the agent's text failed a check) says so in words.
  const template = /template/i.test(title || '')
  return (
    <span title={title || 'Written by AI'} aria-label={template ? 'Template text, not AI' : 'Written by AI'} role="img"
      className={cx('inline-flex items-center gap-1 text-xs font-medium', template ? 'text-muted' : 'text-plum-600')}>
      {template ? 'Template' : <><Sparkles size={15} /> AI</>}
    </span>
  )
}

// Bottom sheet over the current screen (day details, chat, invites). Tap outside or the X to close.
export function Sheet({ title, onClose, children, className, tall }) {
  return (
    <div className="no-print absolute inset-0 z-30 flex items-end bg-plum-950/40 fade-in" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} role="dialog" aria-label={title}
        className={cx('flex w-full flex-col rounded-t-3xl bg-white pb-[max(env(safe-area-inset-bottom),12px)]', tall ? 'h-[92%]' : 'max-h-[85%]', className)}>
        <div className="flex items-center justify-between px-5 pb-2 pt-4">
          <div className="text-[17px] font-semibold">{title}</div>
          <button onClick={onClose} className="-mr-2 rounded-full p-2 hover:bg-blush-50" aria-label="Close"><X size={20} /></button>
        </div>
        <div className="no-scrollbar min-h-0 flex-1 overflow-y-auto px-5">{children}</div>
      </div>
    </div>
  )
}

// One line until tapped: progressive disclosure for pattern cards and long reports.
export function Disclosure({ title, summary, icon: Icon, children, defaultOpen = false, className, right }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className={cx('rounded-2xl bg-white shadow-[0_1px_2px_rgba(74,29,63,0.06)]', className)}>
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-3 px-4 py-3.5 text-left">
        {Icon && <Icon size={18} className="shrink-0 text-plum-600" />}
        <div className="min-w-0 flex-1">
          <div className="font-semibold">{title}</div>
          {summary && <div className="text-sm text-muted">{summary}</div>}
        </div>
        {right}
        <ChevronDown size={18} className={cx('shrink-0 text-muted transition', open && 'rotate-180')} />
      </button>
      <div className={cx('px-4 pb-4', open ? 'fade-in' : 'hidden print:block')}>{children}</div>
    </div>
  )
}

// Renders generated text and turns [S1] (source page) and [KG12] (knowledge-graph fact) tags into numbered chips.
export function AIText({ text, sources = [], className }) {
  const idx = Object.fromEntries(sources.map((s, i) => [s.id, i + 1]))
  const inline = (str, key) => str.split(/(\[(?:S|KG)\d+\])/g).map((p, i) => {
    const m = p.match(/^\[((?:S|KG)\d+)\]$/)
    if (!m) {
      return p.split(/(\*\*[^*\n]+\*\*)/g).map((q, j) => (/^\*\*[^*\n]+\*\*$/.test(q)
        ? <strong key={`${key}-${i}-${j}`} className="font-semibold">{q.slice(2, -2)}</strong>
        : <span key={`${key}-${i}-${j}`}>{q.replace(/\*\*/g, '')}</span>))
    }
    const s = sources.find((x) => x.id === m[1])
    return (
      <a key={`${key}-${i}`} href={s?.url} target="_blank" rel="noreferrer" title={s?.title}
        className="mx-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-plum-700/10 px-1 align-super text-xs font-semibold text-plum-700 no-underline">
        {idx[m[1]] || '?'}
      </a>
    )
  })
  // group lines into paragraphs and lists
  const blocks = []
  for (const raw of (text || '').split('\n')) {
    const line = raw.trimEnd()
    const bullet = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/)
    const heading = line.match(/^\s*#{1,6}\s+(.*)$/)
    if (bullet) {
      const last = blocks[blocks.length - 1]
      if (last?.type === 'list') last.items.push(bullet[1]); else blocks.push({ type: 'list', items: [bullet[1]] })
    } else if (heading) {
      blocks.push({ type: 'heading', text: heading[1] })
    } else if (!line.trim()) {
      blocks.push({ type: 'gap' })
    } else {
      const last = blocks[blocks.length - 1]
      if (last?.type === 'p') last.lines.push(line); else blocks.push({ type: 'p', lines: [line] })
    }
  }
  return (
    <div className={className}>
      <div className="space-y-2 leading-relaxed">
        {blocks.map((b, i) => b.type === 'list' ? (
          <ul key={i} className="list-disc space-y-0.5 pl-5">{b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}</ul>
        ) : b.type === 'heading' ? (
          <p key={i} className="font-semibold">{inline(b.text, `${i}`)}</p>
        ) : b.type === 'p' ? (
          <p key={i} className="whitespace-pre-line">{inline(b.lines.join('\n'), `${i}`)}</p>
        ) : null)}
      </div>
      {sources.length > 0 && (
        <div className="mt-2 space-y-1">
          {sources.map((s, i) => s.url ? (
            <a key={s.id} href={s.url} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 text-xs text-plum-700 hover:underline">
              <span className="font-semibold">{i + 1}.</span> <span className="truncate">{s.title}</span> <ExternalLink size={10} className="shrink-0" />
            </a>
          ) : (
            <div key={s.id} title={s.title} className="flex items-center gap-1.5 text-xs text-plum-700">
              <span className="font-semibold">{i + 1}.</span> <span className="truncate">{s.title}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export function Loading({ label = 'Loading' }) {
  return <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted"><Loader2 size={16} className="animate-spin" /> {label}…</div>
}

export function ErrorBox({ error }) {
  if (!error) return null
  return <div className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{error.message || String(error)}</div>
}

export function Avatar({ name, className }) {
  const initials = name.replace('Dr. ', '').split(' ').map((w) => w[0]).slice(0, 2).join('')
  const palette = ['bg-plum-700', 'bg-sage-600', 'bg-sand-600', 'bg-plum-500']
  const color = palette[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % palette.length]
  return <div className={cx('flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-semibold text-white', color, className)}>{initials}</div>
}

export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="flex flex-col items-center py-10 text-center">
      {Icon && <div className="mb-3 rounded-full bg-blush-100 p-3 text-plum-700"><Icon size={22} /></div>}
      <div className="font-semibold">{title}</div>
      <div className="mt-1 max-w-[260px] text-sm text-muted">{children}</div>
    </div>
  )
}

export function Toast({ message }) {
  if (!message) return null
  return <div className="pointer-events-none absolute bottom-24 left-1/2 z-50 -translate-x-1/2 rounded-full bg-plum-950/90 px-4 py-2 text-sm text-white shadow-lg fade-in">{message}</div>
}
