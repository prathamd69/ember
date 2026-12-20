import { describe, expect, it } from 'vitest'
import { mockCall as m, health } from './mock'
import { claimMessage } from './errors'
import { ApiError } from './types'
const code = (f: () => unknown) => {
  try {
    f()
    return 'ok'
  } catch (e: any) {
    return e.code
  }
}
const row = (p: string, i: string) =>
  (m('GET', '/board?region_id=delhi', undefined, null) as any).stock.find(
    (s: any) => s.point_id === p && s.item_type === i,
  )
const body = (id: string, p: string, s: string, qty: number) => ({
  claim_id: id,
  volunteer_id: 'V1',
  point_id: p,
  shelter_id: s,
  item_type: 'blanket',
  qty,
})
describe('claims', () => {
  it('replays a repeated claim id without reserving twice', () => {
    m('POST', '/claims', body('c1', 'P1', 'S1', 5), null)
    const r: any = m('POST', '/claims', body('c1', 'P1', 'S1', 5), null)
    expect(r.claim_id).toBe('c1')
    expect(row('P1', 'blanket').reserved).toBe(5)
  })
  it('gives one winner for the last bundle and a need-covered conflict', () => {
    expect(code(() => m('POST', '/claims', body('a', 'P2', 'S2', 15), null))).toBe('ok')
    expect(code(() => m('POST', '/claims', body('b', 'P2', 'S2', 10), null))).toBe(
      'NEED_ALREADY_COVERED',
    )
  })
  it('reports insufficient stock', () => {
    expect(code(() => m('POST', '/claims', body('d', 'P3', 'S1', 16), null))).toBe(
      'INSUFFICIENT_STOCK',
    )
  })
  it('guards transitions and flags a disputed count', () => {
    m('POST', '/claims', body('e', 'P1', 'S1', 5), null)
    m('POST', '/claims/e/pickup', {}, null)
    expect(code(() => m('POST', '/claims/e/pickup', {}, null))).toBe('INVALID_STATE')
    expect(code(() => m('POST', '/claims/e/cancel', {}, null))).toBe('INVALID_STATE')
    m('POST', '/claims/e/deliver', { qty_reported: 5 }, null)
    expect((m('POST', '/claims/e/confirm', { qty_received: 3 }, null) as any).status).toBe(
      'DISPUTED',
    )
    expect(health().ok).toBe(true)
  })
  it('maps errors to distinct messages', () => {
    expect(claimMessage(new ApiError(409, 'INSUFFICIENT_STOCK', 'x'))).toMatch(/less stock/)
    expect(claimMessage(new ApiError(409, 'NEED_ALREADY_COVERED', 'x'))).toMatch(/covered/)
    expect(claimMessage(new ApiError(503, 'ERROR', 'x'))).toMatch(/could not confirm/)
  })
})
