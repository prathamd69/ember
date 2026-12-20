# Ember frontend (Aditya)

React 18, TypeScript, Vite, Tailwind, React Router, TanStack Query, Leaflet, Zustand, date-fns, lucide-react, Mock Service Worker, Vitest and React Testing Library.

## Run

```
cp .env.example .env
npm install
npm run dev        # mock mode: Mock Service Worker answers every /v1 call
npm test           # unit, network-layer and component tests
npm run test:north # demo-north fixture race
npm run lint
npm run build
```

## Environment (`.env` is git-ignored; start from `.env.example`)

- `VITE_USE_MOCKS=true|false`. Mock mode shows a MOCK DATA banner. In live mode a failed call never falls back to mock data.
- `VITE_API_BASE_URL`: Pratham's stage base. `/v1` is added exactly once (a trailing `/v1` is stripped).
- `VITE_MOCK_SCENARIO=demo-north`: one point with 20 blankets, one shelter needing 10, two volunteers with capacity 20.
- `VITE_COORDINATOR_ID`: the allowlisted coordinator id from Pratham (default `C1` for mocks).
- Feature switches, set to `true` only when Anant confirms the feature is live: `VITE_P1_EXPIRY`, `VITE_P1_ALERTS`, `VITE_P1_CONFIRM`, `VITE_P1_COLD`, `VITE_P1_RUN`, `VITE_P1_INTAKE`. In mock mode they are all on unless set to `false`.

## Contract types
`src/api/schema.d.ts` is generated from Anant's `docs/openapi.json` (branch `anant/backend-baseline`, commit 59e04e1) and `src/types.ts` re-exports it, so a contract change breaks the build instead of the demo. After the contract changes run `npm run gen:api` (it reads `../docs/openapi.json`, which exists once that branch is merged) and fix any compile errors it reveals.

## Mock controls

The banner has "Drop the next response" (loses the reply to the next change so you can watch claim recovery) and "Toggle 3 second read delay".

## Demo path (for Dhruv)

1. Use two separate browser profiles, not two tabs, so identities and saved claims stay separate.
2. Pick the region, a role, then a seeded user. Both volunteers claim the same last bundle: one wins, the other sees a clear message.
3. Pick up and deliver from My claims. Cancel disappears after pickup.
4. Coordinator: tap Check balances. Only a verified clean answer shows Balanced.
5. Shelter raises a need: volunteers with an active claim get an alert (if alerts are enabled). Suggest my run asks for location once (if enabled).
6. Collection point: type "20 kambal aur 10 jakeet" and confirm each line (if intake is enabled).
   Use the Large text button before recording.
