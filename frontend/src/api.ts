import { useAuth } from './store'
import { ApiError } from './types'
import type { User } from './types'
import { BASE } from './env'
export async function api<T>(
  method: string,
  path: string,
  body?: unknown,
  opts?: { user?: User | null },
): Promise<T> {
  const u = opts?.user === undefined ? useAuth.getState().user : opts.user
  const ctl = new AbortController(),
    t = setTimeout(() => ctl.abort(), 10000),
    headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (u) {
    headers['X-User-Id'] = u.id
    headers['X-Role'] = u.role
  }
  let res: Response
  try {
    res = await fetch(BASE + '/v1' + path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      signal: ctl.signal,
    })
  } catch {
    throw new ApiError(0, 'NETWORK', 'We could not reach the server.')
  } finally {
    clearTimeout(t)
  }
  const data = await res.json().catch(() => null),
    d = data?.detail
  if (!res.ok)
    throw new ApiError(
      res.status,
      data?.error?.code ?? (res.status === 422 ? 'VALIDATION' : 'ERROR'),
      data?.error?.message ??
        (Array.isArray(d)
          ? d.map((x: any) => `${(x.loc ?? []).slice(1).join('.')}: ${x.msg}`).join('; ')
          : res.statusText),
    )
  return data as T
}
