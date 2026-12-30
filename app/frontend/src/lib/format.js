export const parseDate = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
export const fmtDate = (s, opts = { weekday: 'short', month: 'short', day: 'numeric' }) => parseDate(s).toLocaleDateString('en-US', opts)
export const fmtLong = (s) => fmtDate(s, { weekday: 'long', month: 'long', day: 'numeric' })
export const fmtMonth = (y, m) => new Date(y, m - 1, 1).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })
export const hm = (min) => (min == null ? '—' : `${Math.floor(min / 60)}h ${String(Math.round(min % 60)).padStart(2, '0')}m`)
export const SEVERITY = { 1: 'Mild', 2: 'Moderate', 3: 'Severe' }
export const MOOD = { good: 'Good', okay: 'Okay', difficult: 'Difficult' }
export const FLOW = { none: 'None', spotting: 'Spotting', light: 'Light', medium: 'Medium', heavy: 'Heavy' }
export const SLEEPQ = { restful: 'Restful', interrupted: 'Interrupted', poor: 'Poor' }
export function ago(iso, today) {
  if (!iso) return 'never'
  const t = new Date(iso.length <= 16 ? iso + ':00' : iso)
  const now = today ? new Date() : new Date()
  const mins = Math.round((now - t) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const h = Math.round(mins / 60)
  if (h < 24) return `${h}h ago`
  const d = Math.round(h / 24)
  return d === 1 ? 'yesterday' : `${d} days ago`
}
export const addMonth = (y, m, delta) => { const d = new Date(y, m - 1 + delta, 1); return [d.getFullYear(), d.getMonth() + 1] }
export const ym = (y, m) => `${y}-${String(m).padStart(2, '0')}`
