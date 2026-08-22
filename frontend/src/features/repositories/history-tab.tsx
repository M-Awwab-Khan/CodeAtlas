import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api-client"
import { cn } from "@/lib/utils"

function timeAgo(iso: string): string {
  const seconds = Math.max(1, (Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return "just now"
  const minutes = seconds / 60
  if (minutes < 60) return `${Math.floor(minutes)}m ago`
  const hours = minutes / 60
  if (hours < 24) return `${Math.floor(hours)}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export function HistoryTab({ repoId }: { repoId: string }) {
  const snapshots = useQuery({
    queryKey: ["snapshots", repoId],
    queryFn: () => api.repositories.snapshots(repoId),
  })

  if (snapshots.isPending) return null
  const rows = snapshots.data ?? []

  if (rows.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-slate-300 bg-white p-12 text-center text-sm text-slate-500">
        No sync history yet.
      </p>
    )
  }

  return (
    <div className="mx-auto max-w-4xl space-y-2.5">
      {rows.map((s, i) => (
        <div
          key={s.id}
          className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-slate-200 bg-white px-5 py-3.5"
        >
          <span className="font-mono text-[13px] font-medium text-slate-900">
            {s.commit_sha.slice(0, 10)}
          </span>
          {i === 0 && s.status === "active" && (
            <span className="flex items-center gap-1.5 text-xs text-emerald-700">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              current
            </span>
          )}
          {i !== 0 && (
            <span className="text-xs text-slate-400">{s.status}</span>
          )}

          <span className="ml-auto text-xs text-slate-400">{timeAgo(s.started_at)}</span>
        </div>
      ))}

      <div className="px-5 pt-2">
        <p className="mb-2 text-[11px] font-semibold tracking-[0.14em] text-slate-400 uppercase">
          Work per sync
        </p>
        <div className="space-y-1.5">
          {rows.slice(0, 6).map((s, i) => (
            <div key={s.id} className="flex items-center gap-3 text-[12.5px]">
              <span className="w-20 shrink-0 font-mono text-slate-400">{s.commit_sha.slice(0, 7)}</span>
              <span className={cn("w-24 shrink-0", s.trigger === "initial" ? "text-slate-500" : "text-slate-600")}>
                {s.trigger}
              </span>
              <span className="tabular-nums text-slate-600">
                <strong className="font-semibold text-slate-800">{s.chunks_embedded}</strong> embedded
              </span>
              <span className="rounded-md bg-emerald-50 px-2 py-0.5 tabular-nums text-emerald-700">
                {s.chunks_reused} reused
              </span>
              {i === rows.length - 1 && rows.length > 1 && (
                <span className="hidden text-xs text-slate-300 sm:inline">← first index</span>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
