import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { ENV } from './env'
import type { User } from './types'
export const useAuth = create<{ user: User | null; set: (u: User | null) => void }>()(
  persist((set) => ({ user: null, set: (user) => set({ user }) }), { name: `ember-user-${ENV}` }),
)
export const useFocus = create<{
  need?: { shelter_id: string; item_type: string }
  set: (n?: { shelter_id: string; item_type: string }) => void
}>((set) => ({ set: (need) => set({ need }) }))
