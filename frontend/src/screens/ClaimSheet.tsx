import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Minus, Plus, Info } from 'lucide-react'
import { ENV } from '../env'
import { claimMessage } from '../errors'
import { sendClaim, usePending } from '../pending'
import { useAuth } from '../store'
import type { Board, Need } from '../types'
export default function ClaimSheet({
  need,
  board,
  onClose,
  stale,
}: {
  need: Need
  board: Board
  onClose: () => void
  stale?: boolean
}) {
  const u = useAuth((s) => s.user)!,
    nav = useNavigate(),
    qc = useQueryClient(),
    guard = useRef(false)
  const pts = board.stock.filter((s) => s.item_type === need.item_type && s.available > 0)
  const [pid, setPid] = useState(pts[0]?.point_id ?? ''),
    [qty, setQty] = useState(1),
    [busy, setBusy] = useState(false),
    [err, setErr] = useState<unknown>(),
    [checking, setChecking] = useState(false)
  const st = pts.find((p) => p.point_id === pid) ?? pts[0],
    max = st ? Math.min(st.available, need.need_remaining) : 0,
    over = qty > max
  const stuck = usePending((s) =>
    s.items.some(
      (i) =>
        i.state === 'unknown' &&
        i.actor.id === u.id &&
        i.body.shelter_id === need.shelter_id &&
        i.body.item_type === need.item_type,
    ),
  )
  const nm = (id: string) => board.sites.find((s) => s.site_id === id)?.name ?? id
  async function submit() {
    if (guard.current || !st || over || qty < 1) return
    guard.current = true
    setBusy(true)
    setErr(undefined)
    setChecking(false)
    const body = {
      claim_id: crypto.randomUUID(),
      volunteer_id: u.id,
      point_id: st.point_id,
      shelter_id: need.shelter_id,
      item_type: need.item_type,
      qty,
    }
    usePending.getState().add({ body, env: ENV, actor: u, state: 'sending' })
    const r = await sendClaim(body, u)
    guard.current = false
    setBusy(false)
    qc.invalidateQueries()
    if (r.claim) nav('/claims')
    else if (r.unresolved) setChecking(true)
    else setErr(r.error)
  }
  return (
    <section className="card border-4 border-deep space-y-3" aria-label="Claim a bundle">
      <h2 className="font-bold text-lg">
        Deliver {need.item_type}s to {nm(need.shelter_id)}
      </h2>
      {max === 0 ? (
        <p>
          No stock, or no remaining need, for this item right now. Numbers refresh every 5 seconds.
        </p>
      ) : (
        <>
          <label className="block">
            Pick up from
            <select className="inp" value={st?.point_id} onChange={(e) => setPid(e.target.value)}>
              {pts.map((p) => (
                <option key={p.point_id} value={p.point_id}>
                  {nm(p.point_id)} ({p.available} available)
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-center gap-3">
            <button
              className="btn ghost"
              aria-label="Fewer"
              onClick={() => setQty(Math.max(1, qty - 1))}
            >
              <Minus />
            </button>
            <b className="text-2xl w-12 text-center">{qty}</b>
            <button
              className="btn ghost"
              aria-label="More"
              onClick={() => setQty(Math.min(max, qty + 1))}
            >
              <Plus />
            </button>
            <span>of {max} possible</span>
          </div>
          {over && (
            <p className="p-2 rounded bg-glow/30">
              The most you can claim is now {max}. Choose a new quantity.{' '}
              <button className="underline font-bold" onClick={() => setQty(max)}>
                Use {max}
              </button>
            </p>
          )}
          <p className="font-bold">
            {nm(st!.point_id)} to {nm(need.shelter_id)}: {qty} {need.item_type}s
          </p>
          <button
            className="btn w-full"
            disabled={busy || over || qty < 1 || stuck || stale}
            onClick={submit}
          >
            {busy ? 'Claiming…' : `Claim ${qty} ${need.item_type}s`}
          </button>
        </>
      )}
      <div aria-live="polite" className="space-y-2">
        {stale && (
          <p className="p-2 rounded bg-mist">
            Live data is unavailable right now, so claiming is paused until the board refreshes.
          </p>
        )}
        {(checking || stuck) && (
          <p className="p-2 rounded bg-glow/30">
            <b>We’re checking whether your claim went through.</b> Use Retry same claim at the top
            of the page.
          </p>
        )}
        {!!err && (
          <p className="flex gap-2 p-2 rounded bg-glow/30">
            <Info className="shrink-0" />
            {claimMessage(err)}
          </p>
        )}
      </div>
      <button className="btn ghost w-full" onClick={onClose}>
        Close
      </button>
    </section>
  )
}
