import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Circle } from 'lucide-react'
import { feat } from '../features'
import { useAuth } from '../store'
import { ist, useBoard, useClaims, useTick } from '../hooks'
import { LABEL, errText, useAct } from '../ui'
import type { Claim } from '../types'
const STEPS = ['CLAIMED', 'PICKED_UP', 'DELIVERED', 'CONFIRMED']
function Card({ c, nm }: { c: Claim; nm: (id: string) => string }) {
  const act = useAct(),
    qc = useQueryClient(),
    [rep, setRep] = useState(c.qty)
  useTick()
  const idx = STEPS.indexOf(c.status === 'DISPUTED' ? 'CONFIRMED' : c.status),
    left = Math.max(0, Math.floor((Date.parse(c.expires_at) - Date.now()) / 1000)),
    due = feat.expiry && c.status === 'CLAIMED' && left === 0
  useEffect(() => {
    if (due) qc.invalidateQueries({ queryKey: ['claims'] })
  }, [due, qc])
  const go = (a: string, body: object = {}) =>
    act.mutate({ path: `/claims/${c.claim_id}/${a}`, body })
  return (
    <div className="card space-y-2">
      <div className="font-bold">
        {c.qty} {c.item_type}s: {nm(c.point_id)} to {nm(c.shelter_id)}
      </div>
      {idx >= 0 && (
        <ol className="flex flex-wrap gap-x-3 text-sm">
          {STEPS.map((s, i) => (
            <li key={s} className={`flex items-center gap-1 ${i === idx ? 'font-bold' : ''}`}>
              {i <= idx ? <CheckCircle2 size={16} /> : <Circle size={16} />}
              {LABEL[s]}
            </li>
          ))}
        </ol>
      )}
      <div className="text-sm">
        {LABEL[c.status]}. Claimed {ist(c.created_at)}.
        {c.status === 'CLAIMED' &&
          feat.expiry &&
          (due
            ? ' Checking reservation…'
            : ` Expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} if not picked up.`)}
      </div>
      {c.status === 'DISPUTED' && (
        <p className="p-2 rounded bg-glow/30">
          You reported {c.qty_reported} and the shelter received {c.qty_received}. The coordinator
          will review the difference.
        </p>
      )}
      {c.status === 'DELIVERED' && (
        <p className="text-sm">
          Delivered.{feat.confirm && ' Waiting for the shelter to confirm the count.'}
        </p>
      )}
      <div className="flex flex-wrap gap-2 items-center">
        {c.status === 'CLAIMED' && (
          <>
            <button className="btn" disabled={act.isPending} onClick={() => go('pickup')}>
              Mark picked up
            </button>
            <button className="btn ghost" disabled={act.isPending} onClick={() => go('cancel')}>
              Cancel claim
            </button>
          </>
        )}
        {c.status === 'PICKED_UP' && (
          <>
            <input
              className="inp w-24"
              type="number"
              min={1}
              value={rep}
              onChange={(e) => setRep(Number(e.target.value))}
              aria-label="Actual quantity delivered"
            />
            <button
              className="btn"
              disabled={act.isPending || rep < 1}
              onClick={() => go('deliver', { qty_reported: rep })}
            >
              Mark delivered
            </button>
          </>
        )}
        {(c.status === 'CANCELLED' || c.status === 'EXPIRED') && (
          <Link className="btn ghost" to="/board">
            Back to the board
          </Link>
        )}
      </div>
      {c.status === 'CLAIMED' && (
        <p className="text-sm">
          Cancelling releases your reservation back to the board. You cannot cancel after pickup.
        </p>
      )}
      {act.isError && (
        <p role="alert" className="p-2 rounded bg-mist">
          {errText(act.error)}
        </p>
      )}
    </div>
  )
}
export default function Claims() {
  const u = useAuth((s) => s.user)!,
    b = useBoard(u.region),
    q = useClaims(`volunteer_id=${u.id}`),
    nm = (id: string) => b.data?.sites.find((s) => s.site_id === id)?.name ?? id
  if (!q.data)
    return q.isError ? (
      <p className="card" role="alert">
        We could not load your claims. It retries automatically.
      </p>
    ) : (
      <p>Loading your claims…</p>
    )
  if (!q.data.length)
    return (
      <p className="card">You have no claims yet. Open Needs, pick a shelter and claim a bundle.</p>
    )
  return (
    <div className="space-y-3">
      {q.isError && (
        <p className="text-sm">Last refresh failed; these claims may be out of date.</p>
      )}
      {q.data.map((c) => (
        <Card key={c.claim_id} c={c} nm={nm} />
      ))}
    </div>
  )
}
