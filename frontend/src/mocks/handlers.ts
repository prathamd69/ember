import { http, HttpResponse, delay } from 'msw'
import { mockCall } from '../mock'
import { ApiError } from '../types'
export const mockControls = { drop: false, delayMs: 0 }
const bad = (field: string, msg: string) =>
  HttpResponse.json(
    { detail: [{ loc: ['body', field], msg, type: 'value_error' }] },
    { status: 422 },
  )
const posInt = (v: unknown) => Number.isInteger(v) && (v as number) >= 1
function validate(path: string, b: any) {
  if (!b || typeof b !== 'object') return bad('body', 'request body must be a JSON object')
  if (path === '/claims') {
    if (typeof b.claim_id !== 'string' || !b.claim_id) return bad('claim_id', 'field required')
    if (!posInt(b.qty)) return bad('qty', 'must be a positive integer')
  }
  if (path === '/donations' && !posInt(b.qty)) return bad('qty', 'must be a positive integer')
  if (path === '/needs' && (!Number.isInteger(b.delta) || b.delta === 0))
    return bad('delta', 'must be a non-zero integer')
  if (/\/deliver$/.test(path) && !posInt(b.qty_reported))
    return bad('qty_reported', 'must be a positive integer')
  if (/\/confirm$/.test(path) && !(Number.isInteger(b.qty_received) && b.qty_received >= 0))
    return bad('qty_received', 'must be zero or a positive integer')
  if (path === '/intake/parse' && typeof b.text !== 'string') return bad('text', 'field required')
  return null
}
export const handlers = [
  http.all(/\/v1\//, async ({ request }) => {
    const url = new URL(request.url),
      path = url.pathname.replace(/^.*?\/v1/, ''),
      method = request.method
    if (method === 'GET' && mockControls.delayMs) await delay(mockControls.delayMs)
    let body: any
    if (method !== 'GET') {
      body = await request.json().catch(() => undefined)
      const v = validate(path, body)
      if (v) return v
    }
    try {
      const existed =
        method === 'POST' &&
        path === '/claims' &&
        (mockCall('GET', '/claims?limit=1000', undefined, null) as any[]).some(
          (c) => c.claim_id === body.claim_id,
        )
      const r = mockCall(method, path + url.search, body, null)
      if (method !== 'GET' && mockControls.drop) {
        mockControls.drop = false
        return HttpResponse.error()
      }
      return HttpResponse.json(r as any, {
        status:
          method === 'POST' && (path === '/donations' || (path === '/claims' && !existed))
            ? 201
            : 200,
      })
    } catch (e) {
      if (e instanceof ApiError)
        return HttpResponse.json(
          { error: { code: e.code, message: e.message, details: {} } },
          { status: e.status },
        )
      throw e
    }
  }),
]
