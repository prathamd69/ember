// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import type { ReactNode } from 'react'
vi.mock('./api', () => ({ api: vi.fn() }))
vi.mock('./EmberMap', () => ({ default: () => null, Legend: () => null }))
import { api } from './api'
import ClaimSheet from './screens/ClaimSheet'
import PendingClaims from './PendingClaims'
import BoardScreen from './screens/Board'
import Coordinator from './screens/Coordinator'
import Hinglish from './Hinglish'
import { usePending } from './pending'
import { useAuth } from './store'
import { ApiError } from './types'
import type { Board, Need } from './types'
const need: Need = {
  region_id: 'r',
  updated_at: '2026-12-19T00:00:00Z',
  shelter_id: 'S',
  item_type: 'blanket',
  need_remaining: 10,
  in_transit: 0,
  delivered: 0,
  urgency: 2,
  priority: 5,
}
const board = (available: number): Board => ({
  region: {
    region_id: 'r',
    name: 'R',
    center: { lat: 1, lon: 1 },
    zoom: 10,
    item_types: ['blanket'],
    cold_index: 0,
  },
  sites: [
    { site_id: 'P', region_id: 'r', type: 'POINT', name: 'Point A', lat: 1, lon: 1 },
    { site_id: 'S', region_id: 'r', type: 'SHELTER', name: 'Shelter B', lat: 1, lon: 1 },
  ],
  stock: [
    {
      region_id: 'r',
      updated_at: '2026-12-19T00:00:00Z',
      point_id: 'P',
      item_type: 'blanket',
      available,
      reserved: 0,
      delivered: 0,
      donated: available,
    },
  ],
  needs: [need],
  cold_index: 0,
  as_of: '',
})
const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>
    <MemoryRouter>{children}</MemoryRouter>
  </QueryClientProvider>
)
const V1 = { id: 'V1', name: 'Asha', role: 'volunteer' as const, region: 'r' }
const posts = () => vi.mocked(api).mock.calls.filter((c) => c[0] === 'POST' && c[1] === '/claims')
beforeEach(() => {
  useAuth.getState().set(V1)
  usePending.setState({ items: [] })
  vi.mocked(api).mockReset()
})
afterEach(cleanup)
describe('claim sheet', () => {
  it('sends one claim when the button is tapped twice', async () => {
    vi.mocked(api).mockImplementation(async (m: string, p: string) => {
      if (m === 'POST' && p === '/claims') {
        await new Promise((r) => setTimeout(r, 40))
        return { claim_id: 'x', status: 'CLAIMED' }
      }
      return []
    })
    render(<ClaimSheet need={need} board={board(10)} onClose={() => {}} />, { wrapper })
    const btn = screen.getByRole('button', { name: /Claim 1 blankets/ })
    fireEvent.click(btn)
    fireEvent.click(btn)
    await waitFor(() => expect(posts().length).toBe(1))
    expect(posts()[0][2]).toMatchObject({
      volunteer_id: 'V1',
      point_id: 'P',
      shelter_id: 'S',
      qty: 1,
    })
  })
  it('explains a reduced limit instead of silently submitting less', () => {
    const { rerender } = render(<ClaimSheet need={need} board={board(10)} onClose={() => {}} />, {
      wrapper,
    })
    for (let i = 0; i < 3; i++) fireEvent.click(screen.getByLabelText('More'))
    rerender(<ClaimSheet need={need} board={board(2)} onClose={() => {}} />)
    expect(screen.getByText(/The most you can claim is now 2/)).toBeTruthy()
    expect(
      (screen.getByRole('button', { name: /Claim 4 blankets/ }) as HTMLButtonElement).disabled,
    ).toBe(true)
  })
  it('keeps the claim and shows the checking message after a lost response', async () => {
    vi.mocked(api).mockImplementation(async (m: string, p: string) => {
      if (m === 'POST' && p === '/claims') throw new ApiError(0, 'NETWORK', 'lost')
      return []
    })
    render(<ClaimSheet need={need} board={board(10)} onClose={() => {}} />, { wrapper })
    fireEvent.click(screen.getByRole('button', { name: /Claim 1 blankets/ }))
    expect(await screen.findByText(/checking whether your claim went through/)).toBeTruthy()
    expect(usePending.getState().items[0].state).toBe('unknown')
    expect(
      (screen.getByRole('button', { name: /Claim 1 blankets/ }) as HTMLButtonElement).disabled,
    ).toBe(true)
  })
})
describe('role isolation', () => {
  it('shows an unresolved claim only to its own volunteer', async () => {
    vi.mocked(api).mockResolvedValue([])
    usePending.getState().add({
      body: {
        claim_id: 'u1',
        volunteer_id: 'V1',
        point_id: 'P',
        shelter_id: 'S',
        item_type: 'blanket',
        qty: 3,
      },
      env: 'mock',
      actor: V1,
      state: 'unknown',
    })
    useAuth.getState().set({ ...V1, id: 'V2', name: 'Rohan' })
    const a = render(<PendingClaims />, { wrapper })
    await waitFor(() => expect(vi.mocked(api)).toHaveBeenCalled())
    expect(a.container.textContent).toBe('')
    cleanup()
    useAuth.getState().set(V1)
    render(<PendingClaims />, { wrapper })
    expect(await screen.findByText(/checking whether your claim went through/)).toBeTruthy()
  })
})

describe('contract alignment', () => {
  it('shows invariant violation objects as readable text instead of crashing', async () => {
    useAuth.getState().set({ id: 'C1', name: 'Coordinator', role: 'coordinator', region: 'r' })
    vi.mocked(api).mockImplementation((async (_m: string, p: string) => {
      if (p.startsWith('/board')) return board(10)
      if (p.startsWith('/health'))
        return {
          ok: false,
          checked_at: '2026-12-19T10:00:00Z',
          violations: [
            {
              code: 'RESERVED_MISMATCH',
              keys: { point_id: 'P', item_type: 'blanket' },
              expected: 5,
              actual: 4,
            },
          ],
        }
      return []
    }) as never)
    render(<Coordinator />, { wrapper })
    fireEvent.click(await screen.findByRole('button', { name: /Check balances/ }))
    expect(
      await screen.findByText(/reserved mismatch for P, blanket: expected 5, found 4/),
    ).toBeTruthy()
  })
  it('reads the weather age from the region object', async () => {
    useAuth.getState().set(V1)
    const b = board(10)
    b.region.cold_index_updated_at = new Date(Date.now() - 2 * 3600e3).toISOString()
    vi.mocked(api).mockResolvedValue(b as never)
    render(<BoardScreen />, { wrapper })
    expect(await screen.findByText(/Weather updated 2 hours ago/)).toBeTruthy()
  })
  it('shows the low-confidence warning for the contract value LOW', async () => {
    vi.mocked(api).mockResolvedValue({
      items: [{ item_type: 'blanket', qty: 3 }],
      confidence: 'LOW',
      needs_confirmation: true,
    } as never)
    render(<Hinglish pointId="P" />, { wrapper })
    fireEvent.change(screen.getByPlaceholderText(/kambal/), { target: { value: '3 kambal' } })
    fireEvent.click(screen.getByRole('button', { name: 'Read this line' }))
    expect(await screen.findByText(/Low confidence/)).toBeTruthy()
  })
})
