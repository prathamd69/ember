import type { Claim } from './types'
const RANK: Record<string, number> = {
  CLAIMED: 1,
  PICKED_UP: 2,
  DELIVERED: 3,
  CONFIRMED: 4,
  DISPUTED: 4,
  CANCELLED: 4,
  EXPIRED: 4,
}
const known = new Map<string, Claim>()
export const remember = (c: Claim) => {
  const k = known.get(c.claim_id)
  if (!k || RANK[c.status] >= RANK[k.status]) known.set(c.claim_id, c)
}
export const forgetAll = () => known.clear()
export function mergeClaims(list: Claim[], volunteerId: string | null, now = Date.now()) {
  const out = list.map((c) => {
    const k = known.get(c.claim_id)
    return k && RANK[k.status] > RANK[c.status] ? k : c
  })
  list.forEach(remember)
  if (volunteerId)
    for (const k of known.values())
      if (
        k.volunteer_id === volunteerId &&
        !out.some((c) => c.claim_id === k.claim_id) &&
        now - Date.parse(k.created_at) < 60000
      )
        out.unshift(k)
  return out
}
