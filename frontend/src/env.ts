export const MOCK = import.meta.env.VITE_USE_MOCKS === 'true'
export const BASE = (import.meta.env.VITE_API_BASE_URL ?? '')
  .replace(/\/+$/, '')
  .replace(/\/v1$/, '')
export const ENV = MOCK ? 'mock' : BASE || 'live'
