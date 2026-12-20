import { useEffect, useState } from 'react'
import { HashRouter, Routes, Route, Navigate, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import { ENV, MOCK } from './env'
import { feat } from './features'
import { useBoard } from './hooks'
import { useAuth } from './store'
import AlertBanner from './AlertBanner'
import PendingClaims from './PendingClaims'
import Picker, { HOME } from './screens/Picker'
import Board from './screens/Board'
import Claims from './screens/Claims'
import Shelter from './screens/Shelter'
import Point from './screens/Point'
import Coordinator from './screens/Coordinator'
import type { User, Volunteer } from './types'
const NAV = {
  volunteer: [
    ['/board', 'Needs'],
    ['/claims', 'My claims'],
  ],
  shelter: [['/shelter', 'My needs']],
  point: [['/point', 'Stock']],
  coordinator: [['/coordinator', 'Dashboard']],
} as const
const MockBanner = () =>
  MOCK ? (
    <div role="status" className="bg-glow text-ink text-center p-2 font-bold">
      MOCK DATA ({import.meta.env.VITE_MOCK_SCENARIO || 'delhi demo'}). Nothing here is real.{' '}
      <button
        className="underline"
        onClick={() =>
          import('./mocks/handlers').then((m) => {
            m.mockControls.drop = true
          })
        }
      >
        Drop the next response
      </button>{' '}
      <button
        className="underline"
        onClick={() =>
          import('./mocks/handlers').then((m) => {
            m.mockControls.delayMs = m.mockControls.delayMs ? 0 : 3000
          })
        }
      >
        Toggle 3 second read delay
      </button>
    </div>
  ) : null
function Validate({ u }: { u: User }) {
  const set = useAuth((s) => s.set),
    b = useBoard(u.region),
    v = useQuery({
      queryKey: ['vols', ENV, u.region],
      queryFn: () => api<Volunteer[]>('GET', `/volunteers?region_id=${u.region}`),
      enabled: u.role === 'volunteer',
    })
  useEffect(() => {
    if (!b.data) return
    const ok =
      u.role === 'coordinator' ||
      (u.role === 'volunteer'
        ? !v.data || v.data.some((x) => x.volunteer_id === u.id)
        : b.data.sites.some(
            (s) => s.site_id === u.id && s.type === (u.role === 'shelter' ? 'SHELTER' : 'POINT'),
          ))
    if (!ok) set(null)
  }, [b.data, v.data, set, u.id, u.role])
  return null
}
function Layout() {
  const u = useAuth((s) => s.user),
    set = useAuth((s) => s.set),
    nav = useNavigate(),
    qc = useQueryClient(),
    [big, setBig] = useState(false)
  if (!u) return <Navigate to="/" replace />
  return (
    <div className="max-w-3xl mx-auto p-3 space-y-3">
      <Validate u={u} />
      <header className="flex items-center justify-between gap-2">
        <div>
          <b className="text-deep text-xl">Ember</b>
          <div className="text-sm">
            {u.name} ({u.role})
          </div>
        </div>
        <div className="flex gap-2">
          <button
            className="btn ghost"
            aria-pressed={big}
            onClick={() => {
              document.documentElement.style.fontSize = big ? '' : '18px'
              setBig(!big)
            }}
          >
            Large text
          </button>
          <button
            className="btn ghost"
            onClick={() => {
              qc.cancelQueries()
              qc.clear()
              set(null)
              nav('/')
            }}
          >
            Switch user
          </button>
        </div>
      </header>
      <nav className="flex gap-2">
        {NAV[u.role].map(([to, l]) => (
          <NavLink key={to} to={to} className={({ isActive }) => `btn ${isActive ? '' : 'ghost'}`}>
            {l}
          </NavLink>
        ))}
      </nav>
      {u.role === 'volunteer' && (
        <>
          <PendingClaims />
          {feat.alerts && <AlertBanner />}
        </>
      )}
      <Outlet />
    </div>
  )
}
function Gate() {
  const u = useAuth((s) => s.user)
  return u ? <Navigate to={HOME[u.role]} replace /> : <Picker />
}
export default function App() {
  return (
    <HashRouter>
      <MockBanner />
      <Routes>
        <Route path="/" element={<Gate />} />
        <Route element={<Layout />}>
          <Route path="/board" element={<Board />} />
          <Route path="/claims" element={<Claims />} />
          <Route path="/shelter" element={<Shelter />} />
          <Route path="/point" element={<Point />} />
          <Route path="/coordinator" element={<Coordinator />} />
        </Route>
      </Routes>
    </HashRouter>
  )
}
