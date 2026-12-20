import { useState } from 'react'
import { CheckCircle2, XCircle, Loader2 } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../store'
import { Updated, useBoard, useClaims, ist } from '../hooks'
import { LABEL } from '../ui'
import EmberMap, { Legend } from '../EmberMap'
import type { Health } from '../types'
const describe = (v: Health['violations'][number]) =>
  `${v.code.replaceAll('_', ' ').toLowerCase()} for ${Object.values(v.keys).join(', ')}: expected ${v.expected}, found ${v.actual}`
type Audit = { s: 'idle' | 'checking' | 'unavailable' | 'done'; r?: Health; at?: string }
export default function Coordinator() {
  const u = useAuth((s) => s.user)!,
    b = useBoard(u.region),
    feed = useClaims(`region_id=${u.region}&limit=15`),
    [au, setAu] = useState<Audit>({ s: 'idle' })
  async function check() {
    setAu({ s: 'checking' })
    try {
      const r = await api<Health>('GET', `/health/invariant?region_id=${u.region}`)
      setAu({ s: 'done', r, at: r.checked_at })
    } catch {
      setAu({ s: 'unavailable' })
    }
  }
  if (!b.data)
    return b.isError ? (
      <p className="card" role="alert">
        We could not load the region. It retries automatically.
      </p>
    ) : (
      <p>Loading…</p>
    )
  const nm = (id: string) => b.data!.sites.find((s) => s.site_id === id)?.name ?? id,
    ok = au.s === 'done' && au.r?.ok === true && au.r.violations.length === 0
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap justify-between items-center gap-2">
        <div className="flex items-center gap-2 flex-wrap">
          <button className="btn" disabled={au.s === 'checking'} onClick={check}>
            {au.s === 'checking' ? <Loader2 className="animate-spin" /> : null}Check balances
          </button>
          <span role="status" className="font-bold flex items-center gap-1">
            {au.s === 'idle' && 'Not checked yet'}
            {au.s === 'checking' && 'Checking…'}
            {au.s === 'unavailable' && 'Audit unavailable. Try again.'}
            {au.s === 'done' &&
              (ok ? (
                <>
                  <CheckCircle2 />
                  Balanced (checked {ist(au.at!)})
                </>
              ) : (
                <>
                  <XCircle />
                  Not balanced (checked {ist(au.at!)})
                </>
              ))}
          </span>
        </div>
        <Updated at={b.dataUpdatedAt} stale={b.isError} />
      </div>
      {au.s === 'done' && !ok && (
        <ul className="card list-disc pl-6">
          {au.r?.violations.map((v, i) => (
            <li key={i}>{describe(v)}</li>
          ))}
        </ul>
      )}
      <EmberMap board={b.data} />
      <Legend />
      <h2 className="font-bold text-lg">Stock rows from the server</h2>
      {b.data.stock.map((s) => (
        <div key={s.point_id + s.item_type} className="card text-sm">
          <b>
            {nm(s.point_id)}, {s.item_type}s
          </b>
          : {s.available} available, {s.reserved} reserved, {s.delivered} delivered, {s.donated}{' '}
          donated
        </div>
      ))}
      <h2 className="font-bold text-lg">Newest claim activity</h2>
      {feed.data?.length === 0 && (
        <p className="card">No claims yet. Activity appears here as volunteers claim bundles.</p>
      )}
      {feed.data?.map((c) => (
        <div key={c.claim_id} className="card text-sm">
          <b>
            {c.qty} {c.item_type}s
          </b>{' '}
          from {nm(c.point_id)} to {nm(c.shelter_id)}: {LABEL[c.status]} ({ist(c.created_at)})
        </div>
      ))}
    </div>
  )
}
