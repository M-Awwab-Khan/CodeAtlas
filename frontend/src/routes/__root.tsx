import { Outlet, createRootRoute } from '@tanstack/react-router'
import { TanStackRouterDevtools } from '@tanstack/router-devtools'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'

export const Route = createRootRoute({
  component: RootLayout,
  notFoundComponent: NotFound,
})

function RootLayout() {
  return (
    <div className="min-h-dvh bg-plate text-ink antialiased">
      <Outlet />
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
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 px-6 text-center">
      <p className="coordinates text-sm text-vermilion">404 · UNCHARTED SHEET</p>
      <p className="font-display text-3xl">This plate does not exist.</p>
      <a href="/" className="coordinates text-sm text-faded underline decoration-hairline underline-offset-4 hover:text-ink">
        Return to the index
      </a>
    </div>
  )
}
