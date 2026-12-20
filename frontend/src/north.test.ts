import { describe, expect, it } from 'vitest'
import { mockCall as m, health } from './mock'
const A = '30000000-0000-4000-8000-000000000001',
  B = '30000000-0000-4000-8000-000000000002',
  P = '10000000-0000-4000-8000-000000000001',
  S = '20000000-0000-4000-8000-000000000001'
const claim = (id: string, v: string) => ({
  claim_id: id,
  volunteer_id: v,
  point_id: P,
  shelter_id: S,
  item_type: 'blanket',
  qty: 10,
})
const code = (f: () => unknown) => {
  try {
    f()
    return 'ok'
  } catch (e: any) {
    return e.code
  }
}
describe.skipIf(import.meta.env.VITE_MOCK_SCENARIO !== 'demo-north')('demo-north fixture', () => {
  it('loads the fixture ids', () => {
    const b: any = m('GET', '/board?region_id=demo-north', undefined, null)
    expect(b.stock[0].available).toBe(20)
    expect(b.needs[0].need_remaining).toBe(10)
    expect(
      (m('GET', '/volunteers', undefined, null) as any[]).map((v) => v.vehicle_capacity),
    ).toEqual([20, 20])
  })
  it('two volunteers race for 10 blankets: one wins, one sees need covered', () => {
    expect(
      code(() => m('POST', '/claims', claim('40000000-0000-4000-8000-000000000001', A), null)),
    ).toBe('ok')
    expect(
      code(() => m('POST', '/claims', claim('40000000-0000-4000-8000-000000000002', B), null)),
    ).toBe('NEED_ALREADY_COVERED')
    const s: any = m('GET', '/board?region_id=demo-north', undefined, null) as any
    expect([
      s.stock[0].available,
      s.stock[0].reserved,
      s.needs[0].need_remaining,
      s.needs[0].in_transit,
    ]).toEqual([10, 10, 0, 10])
  })
  it('replay is unchanged, pickup removes cancel, deliver settles balances', () => {
    const id = '40000000-0000-4000-8000-000000000001'
    m('POST', '/claims', claim(id, A), null)
    expect(
      (m('GET', '/board?region_id=demo-north', undefined, null) as any).stock[0].reserved,
    ).toBe(10)
    m('POST', `/claims/${id}/pickup`, {}, null)
    expect(code(() => m('POST', `/claims/${id}/cancel`, {}, null))).toBe('INVALID_STATE')
    m('POST', `/claims/${id}/deliver`, { qty_reported: 10 }, null)
    const s: any = (m('GET', '/board?region_id=demo-north', undefined, null) as any).stock[0]
    expect([s.available, s.reserved, s.delivered, s.donated]).toEqual([10, 0, 10, 20])
    expect(health().ok).toBe(true)
  })
})
