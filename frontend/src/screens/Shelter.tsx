import { useState } from 'react'
import { feat } from '../features'
import { useAuth } from '../store'
import { Updated, useBoard, useClaims } from '../hooks'
import { LABEL, errText, useAct } from '../ui'
import type { Claim } from '../types'
function Incoming({ c, from }: { c: Claim; from: string }) {
  const act = useAct(),
    [n, setN] = useState(c.qty_reported ?? c.qty)
  return (
    <div className="card space-y-2">
      <div>
        <b>
          {c.qty} {c.item_type}s
        </b>{' '}
        from {from}: {LABEL[c.status]}
      </div>
      {c.status === 'DELIVERED' && feat.confirm && (
        <div className="flex gap-2 items-center">
          <input
            className="inp w-24"
            type="number"
            min={0}
            value={n}
            onChange={(e) => setN(Number(e.target.value))}
            aria-label="Quantity received"
          />
          <button
            className="btn"
            disabled={act.isPending}
            onClick={() =>
              act.mutate({ path: `/claims/${c.claim_id}/confirm`, body: { qty_received: n } })
            }
          >
            Confirm received
          </button>
        </div>
      )}
      {(c.status === 'CONFIRMED' || c.status === 'DISPUTED') && (
        <p>
          Reported {c.qty_reported}, received {c.qty_received}.
        </p>
      )}
      {act.isError && <p className="p-2 rounded bg-mist">{errText(act.error)}</p>}
    </div>
  )
}
export default function Shelter() {
  const u = useAuth((s) => s.user)!,
    b = useBoard(u.region),
    inc = useClaims(`shelter_id=${u.id}`),
    act = useAct()
  const [item, setItem] = useState(''),
    [qty, setQty] = useState(10),
    [urg, setUrg] = useState(2)
  if (!b.data) return <p>Loading…</p>
  const it = item || b.data.region.item_types[0],
    mine = b.data.needs.filter((n) => n.shelter_id === u.id),
    nm = (id: string) => b.data!.sites.find((s) => s.site_id === id)?.name ?? id
  const post = (sign: number) =>
    act.mutate({
      path: '/needs',
      body: { shelter_id: u.id, item_type: it, delta: sign * qty, urgency: urg },
    })
  return (
    <div className="space-y-3">
      <div className="flex justify-between">
        <h2 className="font-bold text-lg">Your open needs</h2>
        <Updated at={b.dataUpdatedAt} />
      </div>
      {mine.length === 0 && (
        <p className="card">You have not posted a need yet. Use the form below.</p>
      )}
      {mine.map((n) => (
        <div key={n.item_type} className="card">
          <b>{n.item_type}s</b>: still needed {n.need_remaining}. Assigned, including awaiting
          pickup: {n.in_transit}. Delivered: {n.delivered}.
        </div>
      ))}
      <div className="card space-y-2">
        <h3 className="font-bold">Change a need</h3>
        <select
          className="inp"
          value={it}
          onChange={(e) => setItem(e.target.value)}
          aria-label="Item"
        >
          {b.data.region.item_types.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <input
          className="inp"
          type="number"
          min={1}
          value={qty}
          onChange={(e) => setQty(Math.max(1, Number(e.target.value)))}
          aria-label="Quantity"
        />
        <select
          className="inp"
          value={urg}
          onChange={(e) => setUrg(Number(e.target.value))}
          aria-label="Urgency"
        >
          <option value={1}>Low urgency</option>
          <option value={2}>Medium urgency</option>
          <option value={3}>High urgency</option>
        </select>
        <div className="flex gap-2">
          <button className="btn" disabled={act.isPending} onClick={() => post(1)}>
            Raise need
          </button>
          <button className="btn ghost" disabled={act.isPending} onClick={() => post(-1)}>
            Lower need
          </button>
        </div>
        {act.isError && (
          <p role="alert" className="p-2 rounded bg-mist">
            {errText(act.error)}
          </p>
        )}
      </div>
      <h2 className="font-bold text-lg">Incoming deliveries</h2>
      {inc.data?.length === 0 && <p className="card">Nothing is on its way yet.</p>}
      {inc.data
        ?.filter((c) => c.status !== 'CANCELLED' && c.status !== 'EXPIRED')
        .map((c) => (
          <Incoming key={c.claim_id} c={c} from={nm(c.point_id)} />
        ))}
    </div>
  )
}
