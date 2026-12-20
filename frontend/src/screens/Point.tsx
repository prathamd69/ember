import { useState } from 'react'
import { useAuth } from '../store'
import { Updated, useBoard } from '../hooks'
import Hinglish from '../Hinglish'
import { feat } from '../features'
import { errText, useAct } from '../ui'
export default function Point() {
  const u = useAuth((s) => s.user)!,
    b = useBoard(u.region),
    act = useAct(),
    [item, setItem] = useState(''),
    [qty, setQty] = useState(10),
    [donor, setDonor] = useState('')
  if (!b.data) return <p>Loading…</p>
  const it = item || b.data.region.item_types[0],
    mine = b.data.stock.filter((s) => s.point_id === u.id)
  return (
    <div className="space-y-3">
      <div className="flex justify-between">
        <h2 className="font-bold text-lg">Stock at your point</h2>
        <Updated at={b.dataUpdatedAt} />
      </div>
      {mine.length === 0 && <p className="card">No stock logged yet. Add a donation below.</p>}
      {mine.map((s) => (
        <div key={s.item_type} className="card">
          <b>{s.item_type}s</b>: {s.available} available, {s.reserved} reserved, {s.delivered}{' '}
          delivered (donated {s.donated})
        </div>
      ))}
      <div className="card space-y-2">
        <h3 className="font-bold">Log a donation</h3>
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
        <input
          className="inp"
          placeholder="Donor name (optional)"
          value={donor}
          onChange={(e) => setDonor(e.target.value)}
        />
        <button
          className="btn w-full"
          disabled={act.isPending}
          onClick={() =>
            act.mutate(
              {
                path: '/donations',
                body: { point_id: u.id, item_type: it, qty, donor_name: donor || undefined },
              },
              {
                onSuccess: () => {
                  setDonor('')
                  setQty(10)
                },
              },
            )
          }
        >
          Add to stock
        </button>
        {act.isSuccess && (
          <p role="status" className="p-2 rounded bg-mist">
            Added to stock.
          </p>
        )}
        {act.isError && <p className="p-2 rounded bg-mist">{errText(act.error)}</p>}
      </div>
      {feat.intake && <Hinglish pointId={u.id} />}
    </div>
  )
}
