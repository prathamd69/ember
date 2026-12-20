import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { ENV } from '../env'
import { useAuth } from '../store'
import type { Board, Region, Role, Volunteer, User } from '../types'
const COORD_ID = import.meta.env.VITE_COORDINATOR_ID || '50000000-0000-4000-8000-000000000001'
const ROLES: { r: Role; l: string }[] = [
  { r: 'volunteer', l: 'Volunteer' },
  { r: 'shelter', l: 'Shelter' },
  { r: 'point', l: 'Collection point' },
  { r: 'coordinator', l: 'Coordinator' },
]
export const HOME: Record<Role, string> = {
  volunteer: '/board',
  shelter: '/shelter',
  point: '/point',
  coordinator: '/coordinator',
}
export default function Picker() {
  const nav = useNavigate(),
    set = useAuth((s) => s.set)
  const regions = useQuery({
    queryKey: ['regions', ENV],
    queryFn: () => api<Region[]>('GET', '/regions'),
  })
  const [region, setRegion] = useState(''),
    [role, setRole] = useState<Role | ''>('')
  const rid = region || regions.data?.[0]?.region_id || ''
  const people = useQuery({
    queryKey: ['people', ENV, rid, role],
    enabled: !!rid && !!role,
    queryFn: async (): Promise<User[]> => {
      if (role === 'coordinator')
        return [
          {
            id: COORD_ID,
            name: 'Regional coordinator',
            role,
            region: rid,
          },
        ]
      if (role === 'volunteer')
        return (await api<Volunteer[]>('GET', `/volunteers?region_id=${rid}`)).map((v) => ({
          id: v.volunteer_id,
          name: v.name,
          role: 'volunteer' as Role,
          region: rid,
        }))
      const b = await api<Board>('GET', `/board?region_id=${rid}`, undefined, {
        user: { id: COORD_ID, name: 'picker', role: 'coordinator', region: rid },
      })
      return b.sites
        .filter((s) => s.type === (role === 'shelter' ? 'SHELTER' : 'POINT'))
        .map((s) => ({ id: s.site_id, name: s.name, role: role as Role, region: rid }))
    },
  })
  return (
    <main className="max-w-md mx-auto p-4 space-y-4">
      <h1 className="text-3xl font-bold text-deep">Ember</h1>
      <p>Pick who you are for this relief drive.</p>
      <label className="block">
        Region
        <select className="inp" value={rid} onChange={(e) => setRegion(e.target.value)}>
          {regions.data?.map((r) => (
            <option key={r.region_id} value={r.region_id}>
              {r.name}
            </option>
          ))}
        </select>
      </label>
      <div className="grid grid-cols-2 gap-2">
        {ROLES.map((x) => (
          <button
            key={x.r}
            className={`btn ${role === x.r ? '' : 'ghost'}`}
            onClick={() => setRole(x.r)}
          >
            {x.l}
          </button>
        ))}
      </div>
      {role && (
        <div className="space-y-2">
          {people.isLoading && <p>Loading…</p>}
          {people.data?.map((u) => (
            <button
              key={u.id}
              className="card w-full text-left min-h-11 font-bold"
              onClick={() => {
                set(u)
                nav(HOME[u.role])
              }}
            >
              {u.name}
            </button>
          ))}
        </div>
      )}
    </main>
  )
}
