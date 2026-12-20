import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Bell } from 'lucide-react'
import { api } from './api'
import { ENV } from './env'
import { useAuth, useFocus } from './store'
import type { Alert } from './types'
export default function AlertBanner() {
  const u = useAuth((s) => s.user)!,
    nav = useNavigate(),
    key = `ember-dismissed-${ENV}-${u.id}`,
    [gone, setGone] = useState<string[]>(() => {
      try {
        return JSON.parse(localStorage.getItem(key) ?? '[]')
      } catch {
        return []
      }
    })
  const q = useQuery({
    queryKey: ['alerts', ENV, u.id],
    queryFn: () => api<Alert[]>('GET', `/alerts?volunteer_id=${u.id}`),
    refetchInterval: 5000,
  })
  const a = q.data?.find((x) => !gone.includes(x.alert_id))
  if (!a) return null
  const hide = () => {
    const n = [...gone, a.alert_id]
    setGone(n)
    try {
      localStorage.setItem(key, JSON.stringify(n))
    } catch {
      /* storage unavailable: dismissal stays for this session only */
    }
  }
  return (
    <div role="alert" className="card border-4 border-glow space-y-2">
      <div className="flex gap-2">
        <Bell className="shrink-0" />
        <b>{a.message}</b>
      </div>
      <div className="flex gap-2">
        <button
          className="btn"
          onClick={() => {
            useFocus
              .getState()
              .set({ shelter_id: a.payload.shelter_id, item_type: a.payload.item_type })
            hide()
            nav('/board')
          }}
        >
          Review
        </button>
        <button className="btn ghost" onClick={hide}>
          Dismiss
        </button>
      </div>
    </div>
  )
}
