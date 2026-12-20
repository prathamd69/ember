import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2 } from 'lucide-react'
import { api } from './api'
import { claimMessage as errText, isAmbiguous } from './errors'
import type { Draft } from './types'
type Line = {
  item_type: string
  qty: number
  state: 'idle' | 'saving' | 'done' | 'failed' | 'unsure'
  msg?: string
}
export default function Hinglish({ pointId }: { pointId: string }) {
  const qc = useQueryClient(),
    [text, setText] = useState(''),
    [lines, setLines] = useState<Line[]>(),
    [conf, setConf] = useState(''),
    [busy, setBusy] = useState(false),
    [err, setErr] = useState<unknown>()
  const patch = (i: number, p: Partial<Line>) =>
    setLines((ls) => ls?.map((l, j) => (j === i ? { ...l, ...p } : l)))
  async function read() {
    setBusy(true)
    setErr(undefined)
    try {
      const d = await api<Draft>('POST', '/intake/parse', { text, point_id: pointId })
      setConf(d.confidence)
      setLines(d.items.map((x) => ({ ...x, state: 'idle' as const })))
    } catch (e) {
      setErr(e)
    }
    setBusy(false)
  }
  async function confirm() {
    setBusy(true)
    const snap = lines!
    for (let i = 0; i < snap.length; i++) {
      const l = snap[i]
      if (l.state === 'done' || l.state === 'unsure') continue
      patch(i, { state: 'saving', msg: undefined })
      try {
        await api('POST', '/donations', { point_id: pointId, item_type: l.item_type, qty: l.qty })
        patch(i, { state: 'done' })
      } catch (e) {
        patch(
          i,
          isAmbiguous(e)
            ? {
                state: 'unsure',
                msg: 'We could not confirm this line. Check the stock above before adding it again.',
              }
            : { state: 'failed', msg: errText(e) },
        )
      }
    }
    qc.invalidateQueries()
    setBusy(false)
  }
  const editable = lines?.some((l) => l.state === 'idle' || l.state === 'failed')
  return (
    <div className="card space-y-2">
      <h3 className="font-bold">Type a donation in one line</h3>
      <textarea
        className="inp py-2"
        rows={2}
        placeholder="Example: 20 kambal aur 10 jakeet aaye hain"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button className="btn w-full" disabled={busy || !text.trim()} onClick={read}>
        {busy && !lines ? 'Reading…' : 'Read this line'}
      </button>
      {lines &&
        (lines.length === 0 ? (
          <p className="p-2 rounded bg-mist">
            We could not find any items in that line. Try a number followed by an item, such as 10
            jackets.
          </p>
        ) : (
          <div className="space-y-2">
            {conf === 'LOW' && (
              <p className="p-2 rounded bg-glow/30">
                Low confidence. Please correct anything wrong. Nothing is saved until you confirm.
              </p>
            )}
            {lines.map((l, i) => (
              <div key={i}>
                <label className="flex items-center gap-2">
                  <span className="w-24 font-bold">{l.item_type}s</span>
                  <input
                    className="inp w-24"
                    type="number"
                    min={1}
                    disabled={l.state !== 'idle' && l.state !== 'failed'}
                    value={l.qty}
                    onChange={(e) => patch(i, { qty: Math.max(1, Number(e.target.value)) })}
                  />
                  {l.state === 'done' && (
                    <span className="flex items-center gap-1">
                      <CheckCircle2 size={18} />
                      Added
                    </span>
                  )}
                  {l.state === 'saving' && <span>Saving…</span>}
                  {(l.state === 'idle' || l.state === 'failed') && (
                    <button
                      className="btn ghost"
                      onClick={() => setLines((ls) => ls?.filter((_, j) => j !== i))}
                    >
                      Remove
                    </button>
                  )}
                </label>
                {l.msg && (
                  <p className="p-2 rounded bg-mist" role="status">
                    {l.msg}
                  </p>
                )}
              </div>
            ))}
            <div className="flex gap-2">
              <button className="btn" disabled={busy || !editable} onClick={confirm}>
                Confirm and add to stock
              </button>
              <button
                className="btn ghost"
                onClick={() => {
                  setLines(undefined)
                  if (!editable) setText('')
                }}
              >
                {editable ? 'Discard' : 'Done'}
              </button>
            </div>
          </div>
        ))}
      {!!err && (
        <p className="p-2 rounded bg-mist" role="alert">
          {errText(err)}
        </p>
      )}
    </div>
  )
}
