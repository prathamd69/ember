import { MOCK } from './env'
const on = (k: string) => {
  const v = (import.meta.env as Record<string, string | undefined>)[`VITE_P1_${k}`]
  return v === 'true' || (MOCK && v !== 'false')
}
export const feat = {
  expiry: on('EXPIRY'),
  alerts: on('ALERTS'),
  confirm: on('CONFIRM'),
  cold: on('COLD'),
  run: on('RUN'),
  intake: on('INTAKE'),
}
