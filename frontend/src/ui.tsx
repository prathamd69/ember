import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import { remember } from './claimsCache'
import type { Claim } from './types'
export const useAct = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ path, body }: { path: string; body: unknown }) => {
      const r = await api<unknown>('POST', path, body)
      if (r && typeof r === 'object' && 'claim_id' in r) remember(r as Claim)
      return r
    },
    onSettled: () => qc.invalidateQueries(),
  })
}
export { claimMessage as errText } from './errors'
export const LABEL: Record<string, string> = {
  CLAIMED: 'Claimed',
  PICKED_UP: 'Picked up',
  DELIVERED: 'Delivered',
  CONFIRMED: 'Confirmed',
  DISPUTED: 'Disputed: counts differ',
  CANCELLED: 'Cancelled',
  EXPIRED: 'Expired and returned to the board',
}
