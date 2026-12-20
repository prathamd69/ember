import { useQuery } from '@tanstack/react-query'
import { formatDistanceToNowStrict } from 'date-fns'
import { useEffect, useState } from 'react'
import { api } from './api'
import { ENV } from './env'
import { useAuth } from './store'
import { mergeClaims } from './claimsCache'
import type { Board, Claim } from './types'
const useActor = () => useAuth((s) => s.user?.id ?? 'anon')
export const useBoard = (region: string) => {
  const a = useActor()
  return useQuery({
    queryKey: ['board', ENV, region, a],
    queryFn: () => api<Board>('GET', `/board?region_id=${region}`),
    refetchInterval: 5000,
  })
}
export const useClaims = (qs: string) => {
  const a = useActor()
  return useQuery({
    queryKey: ['claims', ENV, a, qs],
    queryFn: async () =>
      mergeClaims(
        await api<Claim[]>('GET', `/claims?${qs}`),
        new URLSearchParams(qs).get('volunteer_id'),
      ),
    refetchInterval: 5000,
  })
}
export function useTick(ms = 1000) {
  const [, s] = useState(0)
  useEffect(() => {
    const i = setInterval(() => s((x) => x + 1), ms)
    return () => clearInterval(i)
  }, [ms])
}
export function Updated({ at, stale }: { at: number; stale?: boolean }) {
  useTick()
  return (
    <span className="text-sm opacity-70">
      {at ? `updated ${formatDistanceToNowStrict(at)} ago` : 'loading…'}
      {stale ? ' (last refresh failed; data may be out of date)' : ''}
    </span>
  )
}
export const ist = (iso: string, tz = 'Asia/Kolkata') =>
  new Intl.DateTimeFormat('en-IN', {
    timeZone: tz,
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(new Date(iso)) + (tz === 'Asia/Kolkata' ? ' IST' : '')
