import { useState } from "react"
import type { FormEvent } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api-client"

export const Route = createFileRoute("/app/")({
  component: DashboardPage,
})

const STATE_TONE: Record<string, string> = {
  idle: "bg-emerald-100 text-emerald-800",
  queued: "bg-amber-100 text-amber-800",
  syncing: "bg-sky-100 text-sky-800",
  failed: "bg-red-100 text-red-700",
  paused: "bg-orange-100 text-orange-800",
}

function StateBadge({ state }: { state: string }) {
  return (
    <Badge className={`border-transparent ${STATE_TONE[state] ?? "bg-slate-100 text-slate-700"}`}>
      {state}
    </Badge>
  )
}

export function DashboardPage() {
  const queryClient = useQueryClient()
  const repositories = useQuery({
    queryKey: ["repositories"],
    queryFn: () => api.repositories.list(),
    refetchInterval: (query) =>
      query.state.data?.some((r) => r.sync_state === "queued" || r.sync_state === "syncing")
        ? 2500
        : false,
  })

  const [fullName, setFullName] = useState("")
  const [branch, setBranch] = useState("main")
  const [error, setError] = useState<string | null>(null)

  const connect = useMutation({
    mutationFn: async () => {
      await api.repositories.connect(fullName.trim(), branch.trim() || "main")
    },
    onSuccess: () => {
      setFullName("")
      setBranch("main")
      setError(null)
      void queryClient.invalidateQueries({ queryKey: ["repositories"] })
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Connection failed"),
  })

  const remove = useMutation({
    mutationFn: (id: string) => api.repositories.remove(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["repositories"] }),
  })

  function handleConnect(event: FormEvent) {
    event.preventDefault()
    if (!/^[\w.-]+\/[\w.-]+$/.test(fullName.trim())) {
      setError("Use the owner/repository form, e.g. acme/api")
      return
    }
    connect.mutate()
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Repositories</h1>
        <p className="mt-1 text-slate-600">
          Connect a GitHub repository — CodeAtlas indexes it and keeps documentation current.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Connect a repository</CardTitle>
          <CardDescription>
            Public repositories work out of the box. The initial index runs in the background.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleConnect} className="flex flex-col gap-2.5 sm:flex-row">
            <Input
              value={fullName}
              onChange={(e) => {
                setFullName(e.target.value)
                setError(null)
              }}
              placeholder="owner/repository"
              className="sm:max-w-xs"
            />
            <Input
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder="branch"
              aria-label="Default branch"
              className="sm:max-w-[10rem]"
            />
            <Button type="submit" disabled={connect.isPending}>
              {connect.isPending ? "Connecting…" : "Connect"}
            </Button>
          </form>
          {error && (
            <p role="alert" className="mt-2 text-sm text-red-600">
              {error}
            </p>
          )}
        </CardContent>
      </Card>

      {repositories.isPending ? (
        <div className="space-y-3">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-20 w-full rounded-xl" />
          ))}
        </div>
      ) : repositories.data && repositories.data.length > 0 ? (
        <ul className="space-y-3">
          {repositories.data.map((repo) => (
            <li key={repo.id}>
              <Card className="transition-shadow hover:shadow-md">
                <CardContent className="flex flex-wrap items-center gap-x-4 gap-y-2 py-4">
                  <Link
                    to="/app/repositories/$repoId"
                    params={{ repoId: repo.id }}
                    className="font-semibold text-slate-900 underline-offset-4 hover:underline"
                  >
                    {repo.full_name}
                  </Link>
                  <StateBadge state={repo.sync_state} />
                  {repo.indexed_commit_sha && (
                    <span className="font-mono text-[11px] text-slate-400">
                      @ {repo.indexed_commit_sha.slice(0, 10)}
                    </span>
                  )}
                  {repo.sync_error && (
                    <span className="w-full text-sm text-red-600">{repo.sync_error}</span>
                  )}
                  <div className="ml-auto flex items-center gap-2">
                    {(repo.sync_state === "queued" || repo.sync_state === "syncing") &&
                      repo.current_sync && (
                        <span className="text-xs text-slate-500">
                          {repo.current_sync.stage} · {repo.current_sync.chunks_embedded} embedded ·{" "}
                          {repo.current_sync.chunks_reused} reused
                        </span>
                      )}
                    <Button variant="ghost" size="sm" onClick={() => remove.mutate(repo.id)}>
                      Remove
                    </Button>
                  </div>
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-slate-500">
          No repositories yet — connect one above.
        </p>
      )}
    </div>
  )
}
