import { beforeEach, describe, expect, it } from 'vitest'
import { forgetAll, mergeClaims, remember } from './claimsCache'
import type { Claim } from './types'
const c = (id: string, status: Claim['status'], v = 'V1', created = Date.now()): Claim => ({
  claim_id: id,
  region_id: 'r',
  updated_at: new Date(created).toISOString(),
  volunteer_id: v,
  point_id: 'P',
  shelter_id: 'S',
  item_type: 'blanket',
  qty: 5,
  status,
  created_at: new Date(created).toISOString(),
  expires_at: new Date(created + 9e5).toISOString(),
})
describe('claim cache', () => {
  beforeEach(forgetAll)
  it('does not let a delayed list regress a status', () => {
    remember(c('a', 'PICKED_UP'))
    expect(mergeClaims([c('a', 'CLAIMED')], 'V1')[0].status).toBe('PICKED_UP')
  })
  it('keeps a just-created claim that a stale list lacks', () => {
    remember(c('b', 'CLAIMED'))
    expect(mergeClaims([], 'V1').map((x) => x.claim_id)).toEqual(['b'])
  })
  it("never adds another volunteer's claim or an old one", () => {
    remember(c('x', 'CLAIMED', 'V2'))
    remember(c('y', 'CLAIMED', 'V1', Date.now() - 120000))
    expect(mergeClaims([], 'V1')).toEqual([])
  })
  it('accepts newer server states', () => {
    remember(c('z', 'CLAIMED'))
    expect(mergeClaims([c('z', 'EXPIRED')], 'V1')[0].status).toBe('EXPIRED')
  })
})
