import { Outlet, createFileRoute, redirect, useNavigate } from "@tanstack/react-router"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/features/auth/auth-context"
import { getToken } from "@/lib/auth"

export const Route = createFileRoute("/app")({
  beforeLoad: () => {
    if (!getToken()) throw redirect({ to: "/login" })
  },
  component: AppLayout,
})

function AppLayout() {
  return <Shell />
}

function Shell() {
  const navigate = useNavigate()
  const auth = useAuth()

  return (
    <div className="min-h-dvh bg-slate-50">
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-5">
          <button
            onClick={() => navigate({ to: "/app" })}
            className="text-[16px] font-semibold tracking-tight text-slate-900"
          >
            Code<span className="text-emerald-600">Atlas</span>
          </button>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-slate-500 sm:inline">{auth.user?.email}</span>
            <Button
              variant="outline"
              size="sm"
              className="h-8 border-slate-300 text-slate-700 hover:bg-slate-100"
              onClick={() => {
                auth.logout()
                void navigate({ to: "/login" })
              }}
            >
              Sign out
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 py-8">
        <Outlet />
      </main>
    </div>
  )
}
