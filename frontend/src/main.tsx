import React from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import 'leaflet/dist/leaflet.css'
import './index.css'
import App from './App'
import { MOCK } from './env'
const qc = new QueryClient({
  defaultOptions: {
    queries: { retry: 2, refetchOnReconnect: true, refetchOnWindowFocus: true },
    mutations: { retry: 0 },
  },
})
async function boot() {
  if (MOCK) {
    const { worker } = await import('./mocks/browser')
    await worker.start({ onUnhandledRequest: 'bypass' })
  }
  createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <QueryClientProvider client={qc}>
        <App />
      </QueryClientProvider>
    </React.StrictMode>,
  )
}
boot()
