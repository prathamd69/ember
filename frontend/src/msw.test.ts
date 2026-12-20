import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
vi.hoisted(() => {
  const m: Record<string, string> = {}
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    writable: true,
    value: {
      getItem: (k: string) => m[k] ?? null,
      setItem: (k: string, v: string) => {
        m[k] = v
      },
      removeItem: (k: string) => {
        delete m[k]
      },
    },
  })
})
import { setupServer } from 'msw/node'
import { handlers, mockControls } from './mocks/handlers'
import { api } from './api'
import { sendClaim, usePending } from './pending'
import { claimMessage } from './errors'
const server = setupServer(...handlers)
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
afterAll(() => server.close())
const raw = (method: string, path: string, body?: unknown) =>
  fetch('http://mock.test/v1' + path, {
    method,
    headers: { 'content-type': 'application/json' },
    body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
  })
const cl = (id: string, p: string, s: string, qty: number) => ({
  claim_id: id,
  volunteer_id: 'V1',
  point_id: p,
  shelter_id: s,
  item_type: 'blanket',
  qty,
})
const user = { id: 'V1', name: 'Asha', role: 'volunteer' as const, region: 'delhi' }
const row = async (p: string, i: string) =>
  (await api<any>('GET', '/board?region_id=delhi')).stock.find(
    (s: any) => s.point_id === p && s.item_type === i,
  )
describe('through the network layer', () => {
  it('creates with 201, replays with 200 and leaves balances unchanged', async () => {
    expect((await raw('POST', '/claims', cl('m1', 'P1', 'S1', 5))).status).toBe(201)
    expect((await raw('POST', '/claims', cl('m1', 'P1', 'S1', 5))).status).toBe(200)
    expect((await row('P1', 'blanket')).reserved).toBe(5)
  })
  it('returns both shortage conflicts', async () => {
    await api('POST', '/claims', cl('m2', 'P2', 'S2', 15))
    await expect(api('POST', '/claims', cl('m3', 'P2', 'S2', 10))).rejects.toMatchObject({
      status: 409,
      code: 'NEED_ALREADY_COVERED',
    })
    await expect(api('POST', '/claims', cl('m4', 'P3', 'S1', 16))).rejects.toMatchObject({
      status: 409,
      code: 'INSUFFICIENT_STOCK',
    })
  })
  it('returns invalid state for a repeated pickup', async () => {
    await api('POST', '/claims/m1/pickup', {})
    await expect(api('POST', '/claims/m1/pickup', {})).rejects.toMatchObject({
      status: 409,
      code: 'INVALID_STATE',
    })
  })
  it('rejects malformed input with 422 and keeps a field message', async () => {
    expect((await raw('POST', '/claims', cl('m5', 'P1', 'S1', 1.5))).status).toBe(422)
    expect((await raw('POST', '/claims', '{bad')).status).toBe(422)
    const e: any = await api('POST', '/donations', {
      point_id: 'P1',
      item_type: 'blanket',
      qty: 0,
    }).catch((x) => x)
    expect(e.status).toBe(422)
    expect(claimMessage(e)).toMatch(/^Please check the entered values: qty/)
  })
  it('recovers from a dropped response with the same claim id and reserves once', async () => {
    const before = (await row('P1', 'blanket')).reserved,
      b = cl('m6', 'P1', 'S4', 5)
    usePending.getState().add({ body: b, env: 'mock', actor: user, state: 'sending' })
    mockControls.drop = true
    const r1 = await sendClaim(b, user)
    expect(r1.unresolved).toBe(true)
    expect(usePending.getState().items.find((i) => i.body.claim_id === 'm6')?.state).toBe('unknown')
    const r2 = await sendClaim(b, user)
    expect(r2.claim?.claim_id).toBe('m6')
    expect(usePending.getState().items.some((i) => i.body.claim_id === 'm6')).toBe(false)
    expect((await row('P1', 'blanket')).reserved).toBe(before + 5)
  })
  it('delays reads when asked', async () => {
    mockControls.delayMs = 300
    const t = Date.now()
    await api('GET', '/board?region_id=delhi')
    expect(Date.now() - t).toBeGreaterThanOrEqual(290)
    mockControls.delayMs = 0
  })
  it('keeps an unresolved claim id after a reload', async () => {
    usePending
      .getState()
      .add({ body: cl('m7', 'P1', 'S4', 2), env: 'mock', actor: user, state: 'sending' })
    const saved = localStorage.getItem('ember-pending')!
    usePending.setState({ items: [] })
    localStorage.setItem('ember-pending', saved)
    await usePending.persist.rehydrate()
    const it = usePending.getState().items.find((i) => i.body.claim_id === 'm7')
    expect(it?.state).toBe('unknown')
    expect(it?.body.qty).toBe(2)
    expect(it?.actor.id).toBe('V1')
  })
})
