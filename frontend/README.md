# CodeAtlas Frontend

Vite + React 19 + TypeScript SPA using TanStack Router (file-based routing), TanStack Query, and Tailwind CSS v4.

## Development

```bash
pnpm install
cp .env.example .env.local
pnpm dev
```

The dev server runs at http://localhost:5173. Route files live in `src/routes/`; the route tree is generated to `src/routeTree.gen.ts` automatically by the Vite plugin on `dev`/`build` (or manually via `pnpm generate-routes`).

## Conventions

- **Routes** (`src/routes/`) — thin: compose feature components, wire loaders via TanStack Query.
- **Features** (`src/features/<domain>/`) — components, hooks, and helpers for a domain (`repositories`, `docs`, `chat`, `search`, `landing`).
- **UI primitives** — shadcn/ui components live in `src/components/ui/` (Base UI + CVA under the hood). Add more with `pnpm dlx shadcn@latest add <component>`. Theme tokens are CSS variables in `src/index.css` (emerald primary on a light slate ground).
- **API access** — go through `src/lib/api-client.ts`; base URL comes from `VITE_API_BASE_URL`.
- **Server state** — TanStack Query; the client instance lives in `src/lib/query-client.ts` and is also available in the router context.
- **Chat streaming** — WebSocket frames per spec §11.5; helper will live in `src/lib/`.
