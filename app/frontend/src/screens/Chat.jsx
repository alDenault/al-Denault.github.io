import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Send, ShieldCheck, AlertTriangle, X, ChevronUp, ChevronDown, History } from 'lucide-react'
import { api } from '../api'
import { AIBadge, AIText, cx } from '../components/ui'
import { fmtDate } from '../lib/format'
import { useDemo } from '../App'

const FALLBACK_QUESTIONS = ['How did I sleep this week?', 'What patterns do you see in my logs?', 'What should I ask my doctor at my next visit?']
const welcome = (name) => ({ role: 'bot', welcome: true, text: `Hi ${name}. Ask me about your patterns, or about menopause in general. I'll show my sources.`, sources: [] })

// Earlier conversations with a date line before each day (shown above the new chat when she opens them).
function withDates(history) {
  const out = []
  let day = null
  for (const m of history) {
    const d = (m.at || '').slice(0, 10)
    if (d && d !== day) { out.push({ role: 'divider', label: fmtDate(d), day: true }); day = d }
    out.push(m)
  }
  return out
}

// Chat opens as a sheet over Home or Log, so closing it returns to the same place. Every time it opens it starts a
// new chat that fills the sheet; earlier chats (her own, plus the synthetic demo history) wait in a small box at the
// top and open above the new chat when she taps it or scrolls up past the top.
// `question` comes from an "Ask about this" link and is sent straight away. The starter questions come from her logs.
export default function ChatSheet({ question, onClose }) {
  const { me } = useDemo()
  const WELCOME = welcome(me?.name?.split(' ')[0] || 'there')
  const [msgs, setMsgs] = useState(null)              // this chat only
  const [history, setHistory] = useState([])          // earlier chats
  const [showEarlier, setShowEarlier] = useState(false)
  const [suggest, setSuggest] = useState(null)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const touchY = useRef(null)
  const newChat = useRef(null)
  const scroller = useRef(null)
  const end = useRef(null)
  const firstScroll = useRef(true)
  const nav = useNavigate()

  useEffect(() => {
    api('/chat/history').then(setHistory).catch(() => setHistory([])).finally(() => setMsgs([WELCOME]))
    api('/chat/suggestions').then((r) => setSuggest(r.questions)).catch(() => setSuggest(FALLBACK_QUESTIONS))
  }, [])                                                                     // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (question && msgs) send(question) }, [msgs !== null])  // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {                         // opens at the top of the new chat; new messages scroll into view
    if (!msgs) return
    if (firstScroll.current) { firstScroll.current = false; return }
    end.current?.scrollIntoView({ behavior: 'smooth' })
  }, [msgs, busy])
  useLayoutEffect(() => {                         // opening earlier chats keeps the new chat where it was, then reveals
    if (!showEarlier || !scroller.current) return  // the most recent earlier day just above it
    scroller.current.scrollTop = newChat.current?.offsetTop - 8 || 0
    const days = scroller.current.querySelectorAll('[data-day]')
    days[days.length - 1]?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [showEarlier])

  const send = async (text) => {
    const t = (text ?? input).trim()
    if (!t || busy) return
    setInput(''); setMsgs((m) => [...(m || [WELCOME]), { role: 'me', text: t }]); setBusy(true)
    try {
      const r = await api('/chat', { method: 'POST', body: { message: t } })
      await new Promise((ok) => setTimeout(ok, 500))
      setMsgs((m) => [...m, { role: 'bot', ...r }])
    } catch (e) {
      const text = e.status === 401
        ? 'You were signed out, usually because the demo was reset or the persona was switched in another window. Please sign in again.'
        : e.message
      setMsgs((m) => [...m, { role: 'bot', text, sources: [] }])
    } finally { setBusy(false) }
  }

  const fresh = msgs && msgs[msgs.length - 1]?.welcome
  const days = [...new Set(history.map((m) => (m.at || '').slice(0, 10)))]
  const last = history.length ? history[history.length - 1] : null
  const lastAsk = [...history].reverse().find((m) => m.role === 'me' && (m.at || '').slice(0, 10) === (last?.at || '').slice(0, 10))
  const openEarlier = () => history.length && setShowEarlier(true)
  const pullUp = (dy) => { if (dy < -12 && !showEarlier && scroller.current?.scrollTop <= 0) openEarlier() }

  return (
    <div className="no-print absolute inset-0 z-30 flex items-end bg-plum-950/40 fade-in" onClick={onClose}>
    <div className="flex h-[92%] w-full flex-col overflow-hidden rounded-t-3xl bg-blush-50" role="dialog" aria-label="Ask MenoEase" onClick={(e) => e.stopPropagation()}>
      <div className="flex items-center justify-between border-b border-blush-200 bg-white px-5 py-3">
        <h1 className="text-[17px] font-semibold">Ask MenoEase</h1>
        <button onClick={onClose} className="-mr-2 rounded-full p-2 hover:bg-blush-50" aria-label="Close"><X size={20} /></button>
      </div>

      <div className="relative min-h-0 flex-1">
        <div ref={scroller} className="no-scrollbar h-full space-y-3 overflow-y-auto px-4 py-4"
          onWheel={(e) => pullUp(-e.deltaY)} onTouchStart={(e) => { touchY.current = e.touches[0].clientY }}
          onTouchMove={(e) => { if (touchY.current != null) pullUp(touchY.current - e.touches[0].clientY) }}>
          {history.length > 0 && !showEarlier && (
            <button onClick={openEarlier} className="flex w-full items-center gap-2.5 rounded-2xl border border-blush-200 bg-white/70 px-3 py-2 text-left hover:border-plum-300">
              <History size={16} className="shrink-0 text-plum-600" />
              <span className="min-w-0 flex-1">
                <span className="block text-xs font-semibold text-plum-700">Earlier chats · {days.length} {days.length === 1 ? 'day' : 'days'}</span>
                {lastAsk && <span className="block truncate text-xs text-muted">{fmtDate(lastAsk.at.slice(0, 10))}: {lastAsk.text}</span>}
              </span>
              <ChevronUp size={16} className="shrink-0 text-muted" />
            </button>
          )}
          {showEarlier && (
            <>
              <button onClick={() => setShowEarlier(false)} className="mx-auto flex items-center gap-1 rounded-full px-3 py-1 text-xs font-medium text-plum-700 hover:bg-white">
                <ChevronDown size={13} /> Hide earlier chats
              </button>
              {withDates(history).map((m, i) => <Bubble key={`h${i}`} m={m} onClose={onClose} nav={nav} />)}
              <div ref={newChat} className="flex items-center gap-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-plum-700">
                <div className="h-px flex-1 bg-blush-200" />New chat · today<div className="h-px flex-1 bg-blush-200" />
              </div>
            </>
          )}
          {!msgs && <div className="py-10 text-center text-sm text-muted">Loading…</div>}
          {msgs?.map((m, i) => <Bubble key={i} m={m} onClose={onClose} nav={nav} />)}
          {busy && <div className="dot-typing flex w-16 gap-1 rounded-2xl bg-white p-3 shadow-sm"><span className="h-2 w-2 rounded-full bg-plum-500" /><span className="h-2 w-2 rounded-full bg-plum-500" /><span className="h-2 w-2 rounded-full bg-plum-500" /></div>}
          {fresh && !busy && suggest && (
            <div className="space-y-2 pt-1">
              {suggest.map((q) => <button key={q} onClick={() => send(q)} className="block w-full rounded-2xl border border-blush-300 bg-white px-4 py-2.5 text-left text-sm font-medium hover:border-plum-500">{q}</button>)}
            </div>
          )}
          <div ref={end} />
        </div>
      </div>

      <form onSubmit={(e) => { e.preventDefault(); send() }} className="border-t border-blush-200 bg-white px-4 pb-2 pt-2.5">
        <div className="flex items-center gap-2">
          <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask a question…" maxLength={2000} aria-label="Your question"
            className="flex-1 rounded-full bg-blush-50 px-4 py-2.5 text-[15px] outline-none focus:ring-2 focus:ring-plum-300" />
          <button disabled={!input.trim() || busy} className={cx('rounded-full p-2.5 text-white', input.trim() ? 'bg-plum-700' : 'bg-plum-300')} aria-label="Send"><Send size={16} /></button>
        </div>
        <div className="mt-1.5 flex items-center justify-center gap-1 text-xs text-muted"><ShieldCheck size={13} /> Not medical advice. Urgent symptoms get safety guidance first.</div>
      </form>
    </div>
    </div>
  )
}


function Bubble({ m, onClose, nav }) {
  return m.role === 'divider' ? (
            <div data-day={m.day ? '1' : undefined} style={{ scrollMarginTop: 44 }}
              className={cx('flex items-center gap-3 py-1 text-[11px] font-semibold uppercase tracking-wide', m.now ? 'text-plum-700' : 'text-muted')}>
              <div className="h-px flex-1 bg-blush-200" />{m.label}<div className="h-px flex-1 bg-blush-200" />
            </div>
          ) : m.role === 'me' ? (
            <div className={cx('ml-auto max-w-[80%] rounded-2xl rounded-br-md px-3.5 py-2.5 text-sm text-white fade-in', m.history ? 'bg-plum-700/80' : 'bg-plum-700')}>{m.text}</div>
          ) : m.escalated ? (
            <div className="max-w-[90%] rounded-2xl rounded-bl-md border border-red-200 bg-red-50 p-3.5 text-sm fade-in">
              <div className="mb-1 flex items-center gap-1.5 font-semibold text-red-800"><AlertTriangle size={16} /> Please get help now</div>
              <p className="text-red-900">{m.text}</p>
              <div className="mt-2 text-xs text-red-800/70">Fixed safety rule, checked before any AI runs.{m.demo ? ' Earlier chat · demo.' : ''}</div>
            </div>
          ) : m.kind === 'support' ? (
            <div className="max-w-[90%] rounded-2xl rounded-bl-md border border-sage-100 bg-sage-50 p-3.5 text-sm fade-in">
              <div className="mb-1 flex items-center gap-1.5 font-semibold text-sage-700"><ShieldCheck size={16} /> You're not alone in this</div>
              <p className="text-ink/90">{m.text}</p>
              <div className="mt-2 text-xs text-sage-700/70">Fixed safety rule, checked before any AI runs.</div>
            </div>
          ) : (
            <div className="max-w-[90%] rounded-2xl rounded-bl-md bg-white p-3.5 text-sm shadow-sm fade-in">
              <div className="mb-1 flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-plum-600">MenoEase</span>
                {m.history
                  ? <span title={m.generated_by} className="text-[11px] font-medium text-muted">{m.demo ? 'Earlier chat · demo' : 'Earlier chat'}</span>
                  : !m.welcome && <AIBadge title={m.generated_by} />}
              </div>
              <AIText text={m.text} sources={m.sources || []} className="text-ink/90" />
              {/Share tab|visit prep/.test(m.text) && (
                <button onClick={() => { onClose(); nav('/share') }} className="mt-2 text-sm font-semibold text-plum-700">Open Share →</button>
              )}
            </div>
          )
}
