import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import { api } from './api'
import { remember } from './claimsCache'
import { isAmbiguous } from './errors'
import type { Claim, User } from './types'
export interface Pending {
  body: {
    claim_id: string
    volunteer_id: string
    point_id: string
    shelter_id: string
    item_type: string
    qty: number
  }
  env: string
  actor: User
  state: 'sending' | 'unknown'
}
export const usePending = create<{
  items: Pending[]
  add: (p: Pending) => void
  remove: (id: string) => void
  mark: (id: string) => void
}>()(
  persist(
    (set) => ({
      items: [],
      add: (p) => set((s) => ({ items: [...s.items, p] })),
      remove: (id) => set((s) => ({ items: s.items.filter((i) => i.body.claim_id !== id) })),
      mark: (id) =>
        set((s) => ({
          items: s.items.map((i) =>
            i.body.claim_id === id ? { ...i, state: 'unknown' as const } : i,
          ),
        })),
    }),
    {
      name: 'ember-pending',
      storage: createJSONStorage(() => globalThis.localStorage),
      onRehydrateStorage: () => (st) => {
        st?.items.forEach((i) => {
          if (i.state === 'sending') i.state = 'unknown'
        })
      },
    },
  ),
)
export async function sendClaim(
  body: Pending['body'],
  user: User,
): Promise<{ claim?: Claim; error?: unknown; unresolved: boolean }> {
  try {
    const claim = await api<Claim>('POST', '/claims', body, { user })
    remember(claim)
    usePending.getState().remove(body.claim_id)
    return { claim, unresolved: false }
  } catch (error) {
    const unresolved = isAmbiguous(error)
    if (unresolved) usePending.getState().mark(body.claim_id)
    else usePending.getState().remove(body.claim_id)
    return { error, unresolved }
  }
}
