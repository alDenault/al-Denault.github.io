import { useEffect, useState } from 'react'
import { fetchPersonas } from '../api'

// Dropdown for choosing which synthetic persona the demo shows. Choosing one re-creates this browser's demo data.
export default function PersonaPicker({ current, onChoose, className = '' }) {
  const [list, setList] = useState([])
  const [busy, setBusy] = useState(false)
  useEffect(() => { fetchPersonas().then(setList).catch(() => {}) }, [])
  if (!list.length) return null
  const sel = list.find((p) => p.id === current) || list[0]
  const pick = async (e) => {
    setBusy(true)
    try { await onChoose(e.target.value) } finally { setBusy(false) }
  }
  return (
    <div className={className}>
      <label htmlFor="persona-picker" className="text-[11px] font-semibold uppercase tracking-wider text-plum-600">Demo persona</label>
      <select id="persona-picker" value={sel.id} onChange={pick} disabled={busy}
        className="mt-1 w-full rounded-xl border border-blush-200 bg-white px-3 py-2 text-sm font-semibold text-plum-900 disabled:opacity-60">
        {list.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
      </select>
      <p className="mt-1 text-xs leading-snug text-muted">{sel.blurb}</p>
    </div>
  )
}