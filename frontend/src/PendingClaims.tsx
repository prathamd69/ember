import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ENV } from './env'
import { claimMessage } from './errors'
import { useClaims } from './hooks'
import { sendClaim, usePending } from './pending'
import { useAuth } from './store'
export default function PendingClaims() {
  const u = useAuth((s) => s.user)!,
    all = usePending((s) => s.items),
    qc = useQueryClient(),
    [busy, setBusy] = useState(''),
    [msg, setMsg] = useState('')
  const items = all.filter(
      (i) =>
        i.env === ENV &&
        i.actor.id === u.id &&
        i.actor.region === u.region &&
        i.state === 'unknown',
    ),
    list = useClaims(`volunteer_id=${u.id}`)
  useEffect(() => {
    list.data?.forEach((c) => usePending.getState().remove(c.claim_id))
  }, [list.data])
  if (!items.length && !msg) return null
  return (
    <div role="alert" className="card border-4 border-glow space-y-2">
      {!!items.length && <b>We’re checking whether your claim went through.</b>}
      {items.map((i) => (
        <div key={i.body.claim_id} className="flex items-center gap-2 flex-wrap">
          <span>
            {i.body.qty} {i.body.item_type}s
          </span>
          <button
            className="btn"
            disabled={busy === i.body.claim_id}
            onClick={async () => {
              setBusy(i.body.claim_id)
              const r = await sendClaim(i.body, i.actor)
              setBusy('')
              qc.invalidateQueries()
              setMsg(r.claim ? 'Your claim went through.' : claimMessage(r.error))
            }}
          >
            Retry same claim
          </button>
        </div>
      ))}
      {msg && <p role="status">{msg}</p>}
    </div>
  )
}
