import { createContext, useContext, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Home as HomeI, CalendarDays, MessageCircle, HeartHandshake, RotateCcw, ChevronDown, Info, Check, UserPlus } from 'lucide-react'
import { api, demoLogin, getPersona, getToken, logout, resetDemo, SIGNED_OUT } from './api'
import { Avatar, cx, Loading, Toast } from './components/ui'
import { APP_MODE } from './lib/mode'
import SignIn from './screens/SignIn'
import Onboarding from './screens/Onboarding'
import AcceptInvite from './screens/AcceptInvite'
import Activity from './screens/Activity'
import Home from './screens/Home'
import Entries from './screens/Journal'
import JournalEntry from './screens/JournalEntry'
import Log from './screens/Insights'
import ChatSheet from './screens/Chat'
import Share from './screens/Share'
import SharePerson from './screens/SharePerson'
import VisitPrep from './screens/VisitPrep'
import SharedWithYou from './screens/SharedWithYou'
import SharedJournal from './screens/SharedJournal'
import PersonaPicker from './components/PersonaPicker'

const Demo = createContext(null)
export const useDemo = () => useContext(Demo)

// Three places, one job each: Home = today, Log = your history and patterns, Share = the people around you.
// Chat is not a place: it opens as a sheet over Home or Log (see ChatSheet).
const TABS = [
  { to: '/home', label: 'Home', icon: HomeI },
  { to: '/log', label: 'Log', icon: CalendarDays },
  { to: '/share', label: 'Share', icon: HeartHandshake },
]
const Chat = createContext(null)
export const useChat = () => useContext(Chat)

export default function App() {
  return APP_MODE ? <PhoneApp /> : <ShowcaseSite />
}

// ---------------------------------------------------------------- accounts: shared by both ways of opening the app
// Who is signed in comes from GET /api/auth/me with the stored bearer token. Nothing on the client decides it.
function useAccount(mode) {
  const nav = useNavigate()
  const [me, setMe] = useState(undefined)          // undefined = checking, null = signed out
  const [users, setUsers] = useState([])
  const [today, setToday] = useState(null)
  const [epoch, setEpoch] = useState(0)            // bump to remount screens after reset / switch
  const [toast, setToast] = useState('')
  const [error, setError] = useState(null)
  const [persona, setPersonaState] = useState(getPersona())
  const flash = (m) => { setToast(m); setTimeout(() => setToast(''), 2200) }
  const home = (u) => nav(u.role === 'primary' ? '/home' : '/shared')

  const loadUsers = () => api('/demo/users').then(setUsers).catch(() => setUsers([]))
  const loadMe = async () => {
    if (!getToken()) {
      // The laptop showcase opens straight into Diane, so a visitor starts from a ready screen.
      if (mode === 'showcase' && !sessionStorage.getItem('menoease.signedOut')) {
        try { setMe(await demoLogin('u_diane')); return } catch { /* demo sign-in off: show the sign-in screen */ }
      }
      setMe(null); return
    }
    try { setMe(await api('/auth/me')) } catch (e) { if (e.status === 401) setMe(null); else setError(e) }
  }
  useEffect(() => {
    api('/health').then((h) => setToday(h.today)).catch(setError)
    loadUsers(); loadMe()
  }, [epoch])
  useEffect(() => {
    const out = () => setMe(null)
    window.addEventListener(SIGNED_OUT, out)
    return () => window.removeEventListener(SIGNED_OUT, out)
  }, [])

  const signedIn = (u, go = true) => { sessionStorage.removeItem('menoease.signedOut'); setMe(u); setEpoch((e) => e + 1); if (go) home(u) }
  const signOut = async (stay = false) => {
    await logout(); sessionStorage.clear(); sessionStorage.setItem('menoease.signedOut', '1')
    setMe(null); if (!stay) nav('/')
  }
  const switchTo = async (id) => {
    try { await logout(); signedIn(await demoLogin(id)) } catch (e) { flash(e.status === 404 ? 'Only demo personas can be opened from here' : e.message) }
  }
  const reset = async () => {
    await resetDemo(); sessionStorage.clear()
    const u = await demoLogin(me?.synthetic ? me.id : 'u_diane').catch(() => null)
    if (u) signedIn(u); else { setMe(null); nav('/') }
    flash('Demo reset to the starting data')
  }
  const openInvite = async (token) => { await logout(); sessionStorage.setItem('menoease.signedOut', '1'); setMe(null); nav(`/invite/${token}`) }
  const accepted = async () => { const u = await api('/auth/me'); signedIn(u, false); nav('/shared'); flash('Invite accepted') }
  const choosePersona = async (id) => {
    try { await resetDemo(id) } catch { flash('Could not switch persona'); return }
    sessionStorage.clear()
    setPersonaState(id)
    if (mode === 'showcase') {                       // the laptop showcase opens straight into the main demo user
      const u = await demoLogin('u_diane').catch(() => null)
      if (u) { signedIn(u); flash('Persona switched'); return }
    }
    setMe(null); setEpoch((e) => e + 1); nav('/'); flash('Persona switched')
  }

  const ctx = { mode, viewer: me?.id, me, users, switchTo: mode === 'showcase' ? switchTo : null, signOut, reset, today, flash,
                refreshUsers: loadUsers, openInvite: mode === 'showcase' ? openInvite : null, persona, choosePersona }
  const screen = <Gate me={me} users={users} epoch={epoch} signedIn={signedIn} accepted={accepted} signOut={signOut}
                       refresh={() => setEpoch((e) => e + 1)} persona={persona} onPersona={choosePersona} />
  return { ctx, error, toast, screen, ready: me !== undefined && today }
}

function Gate({ me, users, epoch, signedIn, accepted, signOut, refresh, persona, onPersona }) {
  const loc = useLocation()
  if (loc.pathname.startsWith('/invite/')) {
    return (
      <Routes>
        <Route path="/invite/:token" element={<AcceptInvite me={me} users={users} onSignedIn={signedIn} onAccepted={accepted} signOut={() => signOut(true)} />} />
      </Routes>
    )
  }
  if (!me) return <SignIn users={users} onSignedIn={signedIn} persona={persona} onPersona={onPersona} />
  if (me.role === 'primary' && !me.onboarded) return <Onboarding me={me} onDone={refresh} />
  return <Shell key={epoch} me={me} />
}

// ---------------------------------------------------------------- /app/ : the MenoEase phone app
function PhoneApp() {
  const { ctx, error, toast, screen, ready } = useAccount('app')
  return (
    <Demo.Provider value={ctx}>
      <div className="flex min-h-full justify-center bg-blush-100">
        <div className="relative flex h-[100dvh] w-full max-w-[480px] flex-col overflow-hidden bg-blush-50 pt-[env(safe-area-inset-top)] md:shadow-xl">
          {error ? (
            <div className="p-6 text-sm text-red-700">Can't reach the MenoEase server. Check that it's running, then pull to refresh.<br /><br />{error.message}</div>
          ) : !ready ? <Loading label="Opening MenoEase" /> : screen}
          <Toast message={toast} />
        </div>
      </div>
    </Demo.Provider>
  )
}

// ---------------------------------------------------------------- / : laptop showcase site
function ShowcaseSite() {
  const { ctx, error, toast, screen, ready } = useAccount('showcase')
  return (
    <Demo.Provider value={ctx}>
      <div className="flex min-h-full items-stretch justify-center md:items-center md:gap-10 md:p-6">
        <SidePanel />
        <Phone>
          {error ? (
            <div className="p-6 text-sm text-red-700">Can't reach the backend. Start it with <code>./start.sh</code>, then reload.<br /><br />{error.message}</div>
          ) : !ready ? <Loading label="Starting demo" /> : screen}
          <Toast message={toast} />
        </Phone>
      </div>
    </Demo.Provider>
  )
}

function Phone({ children }) {
  return (
    <div className="relative flex h-[100dvh] w-full flex-col overflow-hidden bg-blush-50 md:h-[844px] md:max-h-[calc(100vh-48px)] md:w-[400px] md:rounded-[44px] md:border-[10px] md:border-plum-950 md:shadow-2xl">
      {children}
    </div>
  )
}

function Shell({ me }) {
  const loc = useLocation()
  const owner = me.role === 'primary'
  const [chat, setChat] = useState(null)            // null = closed, otherwise { question }
  const openChat = (question = '') => setChat({ question, at: Date.now() })
  const inFlow = loc.pathname.startsWith('/log/day') || loc.pathname === '/log/new'
  const showFab = owner && !chat && (loc.pathname === '/home' || loc.pathname === '/log')
  return (
    <Chat.Provider value={openChat}>
      {!APP_MODE && <MobileRoleBar />}
      <main className="no-scrollbar flex-1 overflow-y-auto" id="scroller">
        <Routes>
          {owner ? (
            <>
              <Route path="/home" element={<Home />} />
              <Route path="/log" element={<Log />} />
              <Route path="/log/entries" element={<Entries />} />
              <Route path="/log/day/:date" element={<JournalEntry />} />
              <Route path="/share" element={<Share />} />
              <Route path="/share/person/:id" element={<SharePerson />} />
              <Route path="/share/note" element={<Navigate to="/share" replace />} />
              <Route path="/share/visit" element={<VisitPrep />} />
              <Route path="/share/activity" element={<Activity />} />
              <Route path="/journal/*" element={<Navigate to="/log" replace />} />
              <Route path="/insights" element={<Navigate to="/log" replace />} />
              <Route path="*" element={<Navigate to="/home" replace />} />
            </>
          ) : (
            <>
              <Route path="/shared" element={<SharedWithYou />} />
              <Route path="/shared/log" element={<SharedJournal />} />
              <Route path="*" element={<Navigate to="/shared" replace />} />
            </>
          )}
        </Routes>
      </main>
      {showFab && (
        <button onClick={() => openChat()} aria-label="Ask MenoEase"
          className="no-print absolute bottom-[84px] right-4 z-20 flex items-center gap-2 rounded-full bg-plum-700 py-3 pl-3.5 pr-4 text-sm font-semibold text-white shadow-lg hover:bg-plum-800">
          <MessageCircle size={20} /> Ask
        </button>
      )}
      {owner && chat && <ChatSheet key={chat.at} question={chat.question} onClose={() => setChat(null)} />}
      {owner && !inFlow && (
        <nav className="no-print grid grid-cols-3 border-t border-blush-200 bg-white px-2 pb-[max(env(safe-area-inset-bottom),6px)] pt-1.5">
          {TABS.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} className={({ isActive }) => cx('flex flex-col items-center gap-0.5 rounded-xl py-1.5 text-xs font-semibold',
              isActive ? 'text-plum-700' : 'text-muted')}>
              {({ isActive }) => (<><span className={cx('rounded-full px-4 py-1', isActive && 'bg-blush-100')}><Icon size={22} /></span>{label}</>)}
            </NavLink>
          ))}
        </nav>
      )}
    </Chat.Provider>
  )
}

// Compact "Viewing as" switcher shown inside the app on phones (the side panel is hidden there).
function MobileRoleBar() {
  const { me, users, switchTo, reset, persona, choosePersona } = useDemo()
  const [open, setOpen] = useState(false)
  if (!me) return null
  return (
    <div className="no-print md:hidden">
      <div className="flex items-center justify-between bg-plum-950 px-4 py-2 text-xs text-white">
        <button onClick={() => setOpen(!open)} className="flex items-center gap-1.5 font-medium">
          Viewing as <span className="font-semibold">{me.name.split(' ')[0] === 'Dr.' ? me.name : me.name.split(' ')[0]}</span> <ChevronDown size={14} />
        </button>
        <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs">Synthetic demo</span>
      </div>
      {open && (
        <div className="absolute inset-x-0 top-8 z-40 space-y-1 rounded-b-2xl bg-white p-3 shadow-xl fade-in">
          <PersonaPicker current={persona} onChoose={async (id) => { setOpen(false); await choosePersona(id) }} className="px-1 pb-2" />
          {users.filter((u) => u.share_status !== 'stopped').map((u) => (
            <button key={u.id} onClick={() => { setOpen(false); switchTo(u.id) }} className="flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-blush-50">
              <Avatar name={u.name} className="h-8 w-8 text-xs" />
              <div className="flex-1"><div className="text-sm font-semibold">{u.name}</div><div className="text-xs text-muted">{u.relationship || 'Primary user'}</div></div>
              {u.id === me.id && <Check size={16} className="text-plum-700" />}
            </button>
          ))}
          <button onClick={() => { setOpen(false); reset() }} className="mt-1 flex w-full items-center justify-center gap-2 rounded-xl border border-blush-200 py-2 text-xs font-semibold text-plum-700">
            <RotateCcw size={14} /> Reset demo
          </button>
        </div>
      )}
    </div>
  )
}

// Desktop presenter panel: who's who, switch roles, reset, what is simulated.
function SidePanel() {
  const { viewer, users, switchTo, reset, signOut, persona, choosePersona } = useDemo()
  return (
    <aside className="no-print hidden w-[340px] shrink-0 md:block">
      <div className="flex items-center gap-2.5">
        <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-plum-700 text-white">
          <svg viewBox="0 0 32 32" className="h-6 w-6"><path d="M8 18c3-7 13-7 16 0" stroke="white" strokeWidth="3" fill="none" strokeLinecap="round" /><circle cx="16" cy="11" r="2.5" fill="white" /></svg>
        </div>
        <div>
          <div className="font-display text-2xl font-semibold text-plum-900">MenoEase</div>
          <div className="text-xs text-muted">Help me understand myself. Help others understand me.</div>
        </div>
      </div>

      <PersonaPicker current={persona} onChoose={choosePersona} className="mt-6" />

      <div className="mt-5 text-xs font-semibold uppercase tracking-wider text-plum-600">Viewing as</div>
      <div className="mt-2 space-y-2">
        {(users || []).filter((u) => u.share_status !== 'stopped').map((u) => (
          <button key={u.id} onClick={() => switchTo(u.id)}
            className={cx('flex w-full items-start gap-3 rounded-2xl border p-3 text-left transition',
              u.id === viewer ? 'border-plum-700 bg-white shadow-md' : 'border-transparent bg-white/60 hover:bg-white')}>
            <Avatar name={u.name} />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-sm font-semibold">{u.name}{u.age ? <span className="font-normal text-muted">{u.age}</span> : null}</div>
              <div className="text-xs font-medium text-plum-600">{u.relationship || 'Primary user'}{u.share_status === 'paused' ? ' · sharing paused' : ''}</div>
              <div className="mt-0.5 text-xs leading-snug text-muted">{u.blurb}</div>
            </div>
          </button>
        ))}
      </div>

      <button onClick={reset} className="mt-4 flex w-full items-center justify-center gap-2 rounded-full border border-plum-700 bg-white py-2.5 text-sm font-semibold text-plum-700 hover:bg-blush-50">
        <RotateCcw size={15} /> Reset demo for the next visitor
      </button>
      <button onClick={() => signOut()} className="mt-2 flex w-full items-center justify-center gap-2 rounded-full bg-white/60 py-2.5 text-sm font-semibold text-plum-700 hover:bg-white">
        <UserPlus size={15} /> Let a visitor sign up as themselves
      </button>

      <div className="mt-6 rounded-2xl bg-white/70 p-4 text-xs leading-relaxed text-muted">
        <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-ink"><Info size={14} /> What is simulated</div>
        <ul className="list-disc space-y-1 pl-4">
          <li>Diane and her family are synthetic personas. No real health data.</li>
          <li>Sleep, heart rate and steps are a simulated tracker feed. The Apple Health / Fitbit "connected" badge and switch are simulated too: no real health app is connected.</li>
          <li>AI text (marked with a sparkle) is a template stand-in for the team's agent when it isn't live. Every number in it is computed from her logs.</li>
          <li>Red-flag rules and the safety check are the team's real code.</li>
          <li>Accounts, passwords, sessions, invites and permission checks are real and enforced by the server. Invite emails are not sent: you copy the link.</li>
        </ul>
      </div>
    </aside>
  )
}