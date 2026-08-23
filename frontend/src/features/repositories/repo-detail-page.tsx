import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import { RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ChatTab } from "@/features/chat/chat-tab"
import { DocsTab } from "@/features/docs/docs-tab"
import { HistoryTab } from "@/features/repositories/history-tab"
import { SearchTab } from "@/features/search/search-tab"
import { api } from "@/lib/api-client"
import { cn } from "@/lib/utils"

export function RepoDetailPage({ repoId }: { repoId: string }) {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState("docs")

  const repo = useQuery({
    queryKey: ["repository", repoId],
    queryFn: () => api.repositories.get(repoId),
    refetchInterval: (query) =>
      ["queued", "syncing"].includes(query.state.data?.sync_state ?? "") ? 2500 : false,
  })

  const resync = useMutation({
    mutationFn: () => api.repositories.sync(repoId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["repository", repoId] }),
  })

  if (repo.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-9 w-72" />
        <Skeleton className="h-40 w-full rounded-xl" />
      </div>
    )
  }

  if (repo.isError) {
    return <p className="py-20 text-center text-slate-500">Repository not found.</p>
  }

  const data = repo.data
  const syncing = data.sync_state === "syncing" || data.sync_state === "queued"

  const TABS = [
    { id: "docs", label: "Documentation" },
    { id: "chat", label: "Chat" },
    { id: "search", label: "Search" },
    { id: "history", label: "History" },
  ]

  return (
    <div>
      <nav aria-label="Breadcrumb" className="mb-3 text-[13px] text-slate-400">
        <Link to="/app" className="underline-offset-4 hover:text-slate-600 hover:underline">
          Repositories
        </Link>
        <span className="mx-1.5">/</span>
        <span className="text-slate-600">{data.full_name}</span>
      </nav>

      <header className="flex flex-wrap items-center gap-x-3.5 gap-y-2">
        <h1 className="text-[22px] font-bold tracking-tight text-slate-900">{data.full_name}</h1>
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium",
            data.sync_state === "idle"
              ? "bg-emerald-50 text-emerald-700"
              : data.sync_state === "failed"
                ? "bg-red-50 text-red-700"
                : data.sync_state === "paused"
                  ? "bg-amber-50 text-amber-700"
                  : "bg-sky-50 text-sky-700",
          )}
        >
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              data.sync_state === "idle"
                ? "bg-emerald-500"
                : data.sync_state === "failed"
                  ? "bg-red-500"
                  : data.sync_state === "paused"
                    ? "bg-amber-500"
                    : "animate-pulse bg-sky-500",
            )}
          />
          {data.sync_state}
        </span>
        {data.sync_state === "paused" && data.pause_reason && (
          <span className="text-xs text-amber-700">{data.pause_reason}</span>
        )}
        {data.indexed_commit_sha && (
          <span className="font-mono text-xs text-slate-400">
            @ {data.indexed_commit_sha.slice(0, 10)}
          </span>
        )}

        <Button
          variant="outline"
          size="sm"
          className="ml-auto h-8 border-slate-300 text-slate-700 hover:bg-slate-100"
          onClick={() => resync.mutate()}
          disabled={resync.isPending || syncing}
        >
          <RefreshCw className={cn("mr-1.5 h-3.5 w-3.5", syncing && "animate-spin")} />
          Re-sync
        </Button>
      </header>

      {data.sync_error && (
        <p className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {data.sync_error}
        </p>
      )}

      <div role="tablist" aria-label="Repository views" className="mt-7 border-b border-slate-200">
        <div className="flex gap-6">
          {TABS.map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className={cn(
                "-mb-px border-b-2 px-1 pb-2.5 pt-1 text-sm font-medium transition-colors",
                tab === t.id
                  ? "border-emerald-600 text-slate-900"
                  : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <div className="pt-8">
        {tab === "docs" && <DocsTab repoId={repoId} />}
        {tab === "chat" && <ChatTab repoId={repoId} />}
        {tab === "search" && <SearchTab repoId={repoId} />}
        {tab === "history" && <HistoryTab repoId={repoId} />}
      </div>
    </div>
  )
}
