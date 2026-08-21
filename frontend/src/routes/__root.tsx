import { Link, Outlet, createRootRoute } from '@tanstack/react-router'
import { TanStackRouterDevtools } from '@tanstack/router-devtools'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'

export const Route = createRootRoute({
  component: RootLayout,
  notFoundComponent: NotFound,
})

function RootLayout() {
  return (
    <div className="min-h-dvh bg-neutral-950 text-neutral-100 antialiased">
      <header className="border-b border-neutral-800">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4">
          <Link to="/" className="text-lg font-semibold tracking-tight">
            Code<span className="text-emerald-400">Atlas</span>
          </Link>
          <nav className="flex items-center gap-6 text-sm text-neutral-400">
            {/* TODO: navigation lands with feature routes (docs, chat, search) */}
            <span>Docs</span>
            <span>Chat</span>
            <span>Search</span>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8">
        <Outlet />
      </main>

      {import.meta.env.DEV && (
        <>
          <TanStackRouterDevtools position="bottom-right" />
          <ReactQueryDevtools initialIsOpen={false} />
        </>
      )}
    </div>
  )
}

function NotFound() {
  return (
    <div className="flex flex-col items-center gap-4 py-24">
      <p className="text-6xl font-bold text-neutral-700">404</p>
      <p className="text-neutral-400">This page does not exist.</p>
      <Link to="/" className="text-sm text-emerald-400 hover:underline">
        Back home
      </Link>
    </div>
  )
}
