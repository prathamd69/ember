import { ApiError } from './types'
import type { Claim, Health, Need, Site, Stock, User } from './types'
const TTL = 900_000,
  COLD = 0.4
const iso = (t: number) => new Date(t).toISOString()
const sites: Site[] = [
  {
    site_id: 'P1',
    type: 'POINT',
    region_id: 'delhi',
    name: 'Nizamuddin collection point',
    lat: 28.5882,
    lon: 77.2507,
  },
  {
    site_id: 'P2',
    type: 'POINT',
    region_id: 'delhi',
    name: 'Karol Bagh collection point',
    lat: 28.6519,
    lon: 77.1909,
  },
  {
    site_id: 'P3',
    type: 'POINT',
    region_id: 'delhi',
    name: 'Dwarka Sector 10 collection point',
    lat: 28.5823,
    lon: 77.05,
  },
  {
    site_id: 'S1',
    type: 'SHELTER',
    region_id: 'delhi',
    name: 'Yamuna Pushta night shelter',
    lat: 28.667,
    lon: 77.254,
  },
  {
    site_id: 'S2',
    type: 'SHELTER',
    region_id: 'delhi',
    name: 'Sarai Kale Khan shelter',
    lat: 28.588,
    lon: 77.259,
  },
  {
    site_id: 'S3',
    type: 'SHELTER',
    region_id: 'delhi',
    name: 'Jama Masjid night shelter',
    lat: 28.6507,
    lon: 77.2334,
  },
  {
    site_id: 'S4',
    type: 'SHELTER',
    region_id: 'delhi',
    name: 'Rohini Sector 3 shelter',
    lat: 28.716,
    lon: 77.113,
  },
]
const mk = (point_id: string, item_type: string, n: number): Stock => ({
  point_id,
  item_type,
  available: n,
  reserved: 0,
  delivered: 0,
  donated: n,
  region_id: 'delhi',
  updated_at: iso(Date.now()),
})
const stock: Stock[] = [
  mk('P1', 'blanket', 60),
  mk('P1', 'jacket', 30),
  mk('P2', 'blanket', 25),
  mk('P2', 'jacket', 40),
  mk('P2', 'sweater', 20),
  mk('P3', 'blanket', 15),
  mk('P3', 'sweater', 50),
]
const nd = (shelter_id: string, item_type: string, n: number, urgency: number): Need => ({
  region_id: 'delhi',
  shelter_id,
  item_type,
  need_remaining: n,
  in_transit: 0,
  delivered: 0,
  urgency,
  priority: 0,
  updated_at: iso(Date.now()),
})
const needs: Need[] = [
  nd('S1', 'blanket', 40, 3),
  nd('S1', 'jacket', 15, 2),
  nd('S2', 'blanket', 20, 2),
  nd('S3', 'jacket', 25, 3),
  nd('S3', 'sweater', 20, 1),
  nd('S4', 'blanket', 30, 2),
  nd('S4', 'sweater', 15, 1),
]
const volunteers = [
  { volunteer_id: 'V1', name: 'Asha', vehicle_capacity: 40 },
  { volunteer_id: 'V2', name: 'Rohan', vehicle_capacity: 30 },
  { volunteer_id: 'V3', name: 'Meera', vehicle_capacity: 60 },
]
const claims: Claim[] = []
const alerts: any[] = []
const km = (a: { lat: number; lon: number }, b: { lat: number; lon: number }) => {
  const r = (x: number) => (x * Math.PI) / 180,
    h =
      Math.sin(r(b.lat - a.lat) / 2) ** 2 +
      Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(r(b.lon - a.lon) / 2) ** 2
  return 2 * 6371 * Math.asin(Math.sqrt(h)) * 1.3
}
const site = (id: string) => sites.find((s) => s.site_id === id)!
const region = {
  region_id: 'delhi',
  name: 'Delhi NCR',
  center: { lat: 28.6139, lon: 77.209 },
  zoom: 11,
  item_types: ['blanket', 'jacket', 'sweater'],
  cold_index: COLD,
  cold_index_updated_at: iso(Date.now() - 20 * 60000),
}
if (import.meta.env?.VITE_MOCK_SCENARIO === 'demo-north') {
  const P = '10000000-0000-4000-8000-000000000001',
    S = '20000000-0000-4000-8000-000000000001'
  sites.splice(
    0,
    sites.length,
    {
      site_id: P,
      type: 'POINT',
      region_id: 'demo-north',
      name: 'Demo north point (synthetic)',
      lat: 28.7,
      lon: 77.15,
    },
    {
      site_id: S,
      type: 'SHELTER',
      region_id: 'demo-north',
      name: 'Demo north shelter (synthetic)',
      lat: 28.72,
      lon: 77.18,
    },
  )
  stock.splice(0, stock.length, mk(P, 'blanket', 20))
  needs.splice(0, needs.length, nd(S, 'blanket', 10, 2))
  volunteers.splice(
    0,
    volunteers.length,
    {
      volunteer_id: '30000000-0000-4000-8000-000000000001',
      name: 'Volunteer A',
      vehicle_capacity: 20,
    },
    {
      volunteer_id: '30000000-0000-4000-8000-000000000002',
      name: 'Volunteer B',
      vehicle_capacity: 20,
    },
  )
  for (const x of [...sites, ...stock, ...needs]) x.region_id = 'demo-north'
  region.region_id = 'demo-north'
  region.name = 'Demo north (synthetic)'
}
const S = (p: string, i: string) => stock.find((s) => s.point_id === p && s.item_type === i)
const N = (p: string, i: string) => needs.find((s) => s.shelter_id === p && s.item_type === i)
function undo(c: Claim, to: Claim['status']) {
  const s = S(c.point_id, c.item_type)!,
    n = N(c.shelter_id, c.item_type)!
  s.reserved -= c.qty
  s.available += c.qty
  n.in_transit -= c.qty
  n.need_remaining += c.qty
  n.updated_at = iso(Date.now())
  c.status = to
}
function sweep() {
  for (const c of claims)
    if (c.status === 'CLAIMED' && Date.parse(c.expires_at) < Date.now()) undo(c, 'EXPIRED')
}
const find = (id: string) => {
  const c = claims.find((x) => x.claim_id === id)
  if (!c) throw new ApiError(404, 'NOT_FOUND', 'Claim not found')
  return c
}
const guard = (c: Claim, s: Claim['status']) => {
  if (c.status !== s)
    throw new ApiError(409, 'INVALID_STATE', `Claim is ${c.status}, expected ${s}`)
}
export function health() {
  const v: Health['violations'] = []
  for (const s of stock) {
    if (s.available + s.reserved + s.delivered !== s.donated || s.available < 0 || s.reserved < 0)
      v.push({
        code: 'POINT_BALANCE_MISMATCH',
        keys: { point_id: s.point_id, item_type: s.item_type },
        expected: s.donated,
        actual: s.available + s.reserved + s.delivered,
      })
    const r = claims
      .filter(
        (c) =>
          c.point_id === s.point_id &&
          c.item_type === s.item_type &&
          (c.status === 'CLAIMED' || c.status === 'PICKED_UP'),
      )
      .reduce((a, c) => a + c.qty, 0)
    if (r !== s.reserved)
      v.push({
        code: 'RESERVED_MISMATCH',
        keys: { point_id: s.point_id, item_type: s.item_type },
        expected: r,
        actual: s.reserved,
      })
  }
  for (const n of needs) {
    const t = claims
      .filter(
        (c) =>
          c.shelter_id === n.shelter_id &&
          c.item_type === n.item_type &&
          (c.status === 'CLAIMED' || c.status === 'PICKED_UP'),
      )
      .reduce((a, c) => a + c.qty, 0)
    if (t !== n.in_transit)
      v.push({
        code: 'IN_TRANSIT_MISMATCH',
        keys: { shelter_id: n.shelter_id, item_type: n.item_type },
        expected: t,
        actual: n.in_transit,
      })
  }
  return { ok: v.length === 0, checked_at: iso(Date.now()), violations: v }
}
export function mockCall(method: string, path: string, b: any, _u: User | null): unknown {
  sweep()
  const u = new URL(path, 'http://x'),
    q = u.searchParams,
    p = u.pathname,
    k = method + ' ' + p
  const out = <T>(x: T): T => structuredClone(x)
  if (k === 'GET /regions') return out([region])
  if (k === 'GET /volunteers') return out(volunteers)
  if (k === 'GET /board') {
    const ns = needs
      .map((n) => ({ ...n, priority: Math.round(n.need_remaining * n.urgency * (1 + 2 * COLD)) }))
      .sort((a, c) => c.priority - a.priority)
    return out({
      region,
      sites,
      stock,
      needs: ns,
      cold_index: COLD,
      as_of: iso(Date.now()),
    })
  }
  if (k === 'GET /health/invariant') return health()
  if (k === 'POST /donations') {
    let s = S(b.point_id, b.item_type)
    if (!s) {
      s = mk(b.point_id, b.item_type, 0)
      stock.push(s)
    }
    s.available += b.qty
    s.donated += b.qty
    return out(s)
  }
  if (k === 'POST /needs') {
    let n = N(b.shelter_id, b.item_type)
    if (!n) {
      n = nd(b.shelter_id, b.item_type, 0, b.urgency ?? 1)
      needs.push(n)
    }
    if (n.need_remaining + b.delta < 0)
      throw new ApiError(409, 'NEED_BELOW_ZERO', 'Need cannot go below zero')
    n.need_remaining += b.delta
    n.updated_at = iso(Date.now())
    if (b.urgency) n.urgency = b.urgency
    if (b.delta > 0) {
      const sh = site(b.shelter_id),
        best = stock
          .filter((x) => x.item_type === b.item_type && x.available > 0)
          .map((x) => ({ x, d: km(site(x.point_id), sh) }))
          .sort((a, c) => a.d - c.d)[0]
      const msg =
        `${sh.name} needs +${b.delta} ${b.item_type}s.` +
        (best
          ? ` ${site(best.x.point_id).name} has ${best.x.available}, +${best.d.toFixed(1)} km.`
          : ' No stock is available nearby right now.')
      for (const v of new Set(
        claims
          .filter((c) => c.status === 'CLAIMED' || c.status === 'PICKED_UP')
          .map((c) => c.volunteer_id),
      ))
        alerts.push({
          alert_id: crypto.randomUUID(),
          volunteer_id: v,
          type: 'NEED_CHANGED',
          message: msg,
          payload: {
            shelter_id: b.shelter_id,
            item_type: b.item_type,
            extra_qty: b.delta,
            suggested_point_id: best?.x.point_id ?? '',
            extra_km: best ? Math.round(best.d * 10) / 10 : 0,
          },
          created_at: iso(Date.now()),
        })
    }
    return out(n)
  }
  if (k === 'POST /claims') {
    const ex = claims.find((c) => c.claim_id === b.claim_id)
    if (ex) return out(ex)
    const s = S(b.point_id, b.item_type),
      n = N(b.shelter_id, b.item_type)
    if (!s || s.available < b.qty)
      throw new ApiError(409, 'INSUFFICIENT_STOCK', 'Not enough stock left at this point')
    if (!n || n.need_remaining < b.qty)
      throw new ApiError(409, 'NEED_ALREADY_COVERED', 'This need is already covered')
    s.available -= b.qty
    s.reserved += b.qty
    n.need_remaining -= b.qty
    n.in_transit += b.qty
    n.updated_at = iso(Date.now())
    const c: Claim = {
      claim_id: b.claim_id,
      region_id: region.region_id,
      updated_at: iso(Date.now()),
      volunteer_id: b.volunteer_id,
      point_id: b.point_id,
      shelter_id: b.shelter_id,
      item_type: b.item_type,
      qty: b.qty,
      status: 'CLAIMED',
      created_at: iso(Date.now()),
      expires_at: iso(Date.now() + TTL),
    }
    claims.push(c)
    return out(c)
  }
  if (k === 'GET /claims') {
    const v = q.get('volunteer_id'),
      sh = q.get('shelter_id'),
      lim = Number(q.get('limit') || 100)
    return out(
      claims
        .filter((c) => (!v || c.volunteer_id === v) && (!sh || c.shelter_id === sh))
        .sort((a, c) => c.created_at.localeCompare(a.created_at))
        .slice(0, lim),
    )
  }
  if (k === 'GET /alerts')
    return out(
      alerts
        .filter((a) => a.volunteer_id === q.get('volunteer_id'))
        .sort((a, c) => c.created_at.localeCompare(a.created_at)),
    )
  if (k === 'GET /runs/suggest') {
    let cap =
        volunteers.find((x) => x.volunteer_id === q.get('volunteer_id'))?.vehicle_capacity ?? 30,
      pos = { lat: Number(q.get('lat')), lon: Number(q.get('lon')) }
    const used = new Map<string, number>(),
      stops: any[] = []
    for (let i = 0; i < 3 && cap > 0; i++) {
      let best: any = null
      for (const st of stock)
        for (const nn of needs) {
          if (st.item_type !== nn.item_type) continue
          const qt = Math.min(
            st.available - (used.get('S' + st.point_id + st.item_type) ?? 0),
            nn.need_remaining - (used.get('N' + nn.shelter_id + nn.item_type) ?? 0),
            cap,
          )
          if (qt <= 0) continue
          const d = km(pos, site(st.point_id)) + km(site(st.point_id), site(nn.shelter_id)),
            sc = (qt * nn.urgency * (1 + COLD)) / (d + 1)
          if (!best || sc > best.sc) best = { sc, st, nn, qt, d }
        }
      if (!best) break
      used.set(
        'S' + best.st.point_id + best.st.item_type,
        (used.get('S' + best.st.point_id + best.st.item_type) ?? 0) + best.qt,
      )
      used.set(
        'N' + best.nn.shelter_id + best.nn.item_type,
        (used.get('N' + best.nn.shelter_id + best.nn.item_type) ?? 0) + best.qt,
      )
      cap -= best.qt
      pos = site(best.nn.shelter_id)
      stops.push({
        point: site(best.st.point_id),
        shelter: site(best.nn.shelter_id),
        item_type: best.st.item_type,
        qty: best.qt,
        km: Math.round(best.d * 10) / 10,
      })
    }
    return out({ stops })
  }
  if (k === 'POST /intake/parse') {
    const dict: Record<string, string> = {
      kambal: 'blanket',
      kambalein: 'blanket',
      blanket: 'blanket',
      blankets: 'blanket',
      jakeet: 'jacket',
      jakeets: 'jacket',
      jacket: 'jacket',
      jackets: 'jacket',
      sweater: 'sweater',
      sweaters: 'sweater',
      sweter: 'sweater',
    }
    const t = String(b.text).toLowerCase(),
      acc = new Map<string, number>()
    for (const x of t.matchAll(/(\d+)\s*([a-z]+)/g))
      if (dict[x[2]]) acc.set(dict[x[2]], (acc.get(dict[x[2]]) ?? 0) + Number(x[1]))
    const rest = t.replace(/(\d+)\s*([a-z]+)/g, (w, _n, word) => (dict[word] ? ' ' : w))
    for (const x of rest.matchAll(/([a-z]+)\s*[:x-]?\s*(\d+)/g))
      if (dict[x[1]]) acc.set(dict[x[1]], (acc.get(dict[x[1]]) ?? 0) + Number(x[2]))
    return {
      items: [...acc].map(([item_type, qty]) => ({ item_type, qty })),
      confidence: 'LOW',
      needs_confirmation: true,
    }
  }
  const m = p.match(/^\/claims\/([^/]+)\/(pickup|deliver|cancel|confirm)$/)
  if (method === 'POST' && m) {
    const c = find(m[1]),
      s = S(c.point_id, c.item_type)!,
      n = N(c.shelter_id, c.item_type)!
    if (m[2] === 'pickup') {
      guard(c, 'CLAIMED')
      c.status = 'PICKED_UP'
    } else if (m[2] === 'deliver') {
      guard(c, 'PICKED_UP')
      s.reserved -= c.qty
      s.delivered += c.qty
      n.in_transit -= c.qty
      n.delivered += c.qty
      n.updated_at = iso(Date.now())
      c.status = 'DELIVERED'
      c.qty_reported = b.qty_reported ?? c.qty
    } else if (m[2] === 'cancel') {
      guard(c, 'CLAIMED')
      undo(c, 'CANCELLED')
    } else {
      guard(c, 'DELIVERED')
      c.qty_received = b.qty_received
      c.status = b.qty_received === c.qty ? 'CONFIRMED' : 'DISPUTED'
    }
    c.updated_at = iso(Date.now())
    return out(c)
  }
  throw new ApiError(404, 'NOT_FOUND', `No mock for ${k}`)
}
