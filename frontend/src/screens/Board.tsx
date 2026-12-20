import { useEffect, useState } from 'react'
import { formatDistanceToNowStrict } from 'date-fns'
import { feat } from '../features'
import { AlertTriangle, List, Map as MapIcon, RefreshCw } from 'lucide-react'
import { api } from '../api'
import { useAuth, useFocus } from '../store'
import { Updated, useBoard } from '../hooks'
import ClaimSheet from './ClaimSheet'
import EmberMap, { Legend } from '../EmberMap'
import type { Need, Stop } from '../types'
const URG = ['', 'Low urgency', 'Medium urgency', 'High urgency']
export default function Board() {
  const u = useAuth((s) => s.user)!,
    q = useBoard(u.region),
    focus = useFocus((f) => f.need)
  const [need, setNeed] = useState<Need>(),
    [run, setRun] = useState<Stop[]>(),
    [origin, setOrigin] = useState<[number, number]>(),
    [busy, setBusy] = useState(false),
    [runMsg, setRunMsg] = useState(''),
    [view, setView] = useState<'list' | 'map'>('list')
  useEffect(() => {
    if (focus && q.data) {
      const n = q.data.needs.find(
        (x) => x.shelter_id === focus.shelter_id && x.item_type === focus.item_type,
      )
      if (n) setNeed(n)
      useFocus.getState().set(undefined)
    }
  }, [focus, q.data])
  if (!q.data)
    return q.isError ? (
      <p className="card" role="alert">
        We could not load the board. It retries automatically; check your connection.
      </p>
    ) : (
      <p>Loading the board…</p>
    )
  const b = q.data,
    name = (id: string) => b.sites.find((s) => s.site_id === id)?.name ?? id,
    open = b.needs.filter((n) => n.need_remaining > 0)
  const cur =
    need && b.needs.find((x) => x.shelter_id === need.shelter_id && x.item_type === need.item_type)
  const route =
    run?.length && origin
      ? ([
          origin,
          ...run.flatMap((x) => [
            [x.point.lat, x.point.lon],
            [x.shelter.lat, x.shelter.lon],
          ]),
        ] as [number, number][])
      : undefined
  async function plan() {
    setBusy(true)
    setRunMsg('')
    setRun(undefined)
    try {
      const pos = await new Promise<GeolocationPosition>((res, rej) =>
        navigator.geolocation
          ? navigator.geolocation.getCurrentPosition(res, rej, { timeout: 8000 })
          : rej(new Error('no location')),
      )
      setOrigin([pos.coords.latitude, pos.coords.longitude])
      setRun(
        (
          await api<{ stops: Stop[] }>(
            'GET',
            `/runs/suggest?volunteer_id=${u.id}&lat=${pos.coords.latitude}&lon=${pos.coords.longitude}`,
          )
        ).stops,
      )
      setView('map')
    } catch (e) {
      setRunMsg(
        (e as { code?: number }).code === 1 || (e as Error).message === 'no location'
          ? 'Location was not shared, so no run can be suggested. You can still choose a need from the list.'
          : 'Could not plan a run. The list below still works.',
      )
    }
    setBusy(false)
  }
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <button
          className={`btn ${view === 'list' ? '' : 'ghost'}`}
          aria-pressed={view === 'list'}
          onClick={() => setView('list')}
        >
          <List size={18} />
          List
        </button>
        <button
          className={`btn ${view === 'map' ? '' : 'ghost'}`}
          aria-pressed={view === 'map'}
          onClick={() => setView('map')}
        >
          <MapIcon size={18} />
          Map
        </button>
        <button className="btn ghost" onClick={() => q.refetch()}>
          <RefreshCw size={18} />
          Refresh
        </button>
      </div>
      {view === 'map' && (
        <>
          <EmberMap
            board={b}
            route={route}
            selected={need?.shelter_id}
            onSelect={(id) => setNeed(open.find((n) => n.shelter_id === id))}
          />
          <Legend />
        </>
      )}
      <div className="flex justify-between flex-wrap">
        {feat.cold ? (
          <span>
            <b>Cold index {b.cold_index.toFixed(2)} (0 mild, 1 freezing)</b>
            {b.region.cold_index_updated_at && (
              <span className="text-sm">
                {' '}
                Weather updated{' '}
                {formatDistanceToNowStrict(Date.parse(b.region.cold_index_updated_at))} ago
                {Date.now() - Date.parse(b.region.cold_index_updated_at) > 3 * 3600e3
                  ? ' (stale: older than 3 hours)'
                  : ''}
                .
              </span>
            )}
          </span>
        ) : (
          <span />
        )}
        <Updated at={q.dataUpdatedAt} stale={q.isError} />
      </div>
      {feat.run && (
        <>
          <button className="btn w-full" disabled={busy} onClick={plan}>
            {busy ? 'Planning…' : 'Suggest my run (uses your location once)'}
          </button>
          {runMsg && (
            <p className="p-2 rounded bg-mist" role="status">
              {runMsg}
            </p>
          )}
          {run &&
            (run.length === 0 ? (
              <p className="card">
                No run to suggest: nothing is both in stock and needed right now.
              </p>
            ) : (
              <div className="card space-y-2">
                <b>
                  Suggested run, shown as a dashed line on the map. Nothing is reserved until you
                  claim each stop.
                </b>
                {run.map((x, i) => (
                  <div key={i}>
                    Stop {i + 1}: pick up {x.qty} {x.item_type}s at {x.point.name}, deliver to{' '}
                    {x.shelter.name} (about {x.km} km)
                    <button
                      className="btn ghost ml-2"
                      onClick={() =>
                        setNeed(
                          b.needs.find(
                            (n) =>
                              n.shelter_id === x.shelter.site_id && n.item_type === x.item_type,
                          ),
                        )
                      }
                    >
                      Review this stop
                    </button>
                  </div>
                ))}
              </div>
            ))}
        </>
      )}
      <details className="card">
        <summary className="font-bold min-h-11 flex items-center">
          Stock at collection points
        </summary>
        {b.sites
          .filter((x) => x.type === 'POINT')
          .map((p) => (
            <div key={p.site_id}>
              <b>{p.name}</b>:{' '}
              {b.stock
                .filter((x) => x.point_id === p.site_id && x.available > 0)
                .map((x) => `${x.available} ${x.item_type}s`)
                .join(', ') || 'no stock'}
            </div>
          ))}
      </details>
      {open.length === 0 && (
        <p className="card">
          Every need is covered right now. New needs appear here as shelters post them.
        </p>
      )}
      {open.map((n) => (
        <button
          key={n.shelter_id + n.item_type}
          onClick={() => setNeed(n)}
          className={`card w-full text-left min-h-11 ${need?.shelter_id === n.shelter_id && need.item_type === n.item_type ? 'border-4 border-deep' : ''}`}
        >
          <div className="font-bold">{name(n.shelter_id)}</div>
          <div>
            {n.need_remaining} {n.item_type}s needed ({n.in_transit} assigned)
          </div>
          <div className="text-sm flex items-center gap-1">
            {n.urgency === 3 && <AlertTriangle size={16} />}
            {URG[n.urgency]}, priority {n.priority}
          </div>
          {n.updated_at && (
            <div className="text-sm opacity-70">
              Updated {formatDistanceToNowStrict(Date.parse(n.updated_at))} ago
            </div>
          )}
        </button>
      ))}
      {cur && (
        <ClaimSheet
          key={cur.shelter_id + cur.item_type}
          need={cur}
          board={b}
          onClose={() => setNeed(undefined)}
          stale={q.isError}
        />
      )}
    </div>
  )
}
