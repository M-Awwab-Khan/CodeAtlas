import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { AlertTriangle, Clock3 } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api-client"
import { cn } from "@/lib/utils"
import { CitedMarkdown } from "./cited-markdown"

export function DocsTab({ repoId }: { repoId: string }) {
  const chapters = useQuery({
    queryKey: ["chapters", repoId],
    queryFn: () => api.docs.chapters(repoId),
  })
  const [activeSection, setActiveSection] = useState<string | null>(null)
  const firstSlug = chapters.data?.[0]?.sections[0]?.slug ?? null
  const selectedSlug = activeSection ?? firstSlug

  const section = useQuery({
    queryKey: ["section", repoId, selectedSlug],
    queryFn: () => api.docs.section(repoId, selectedSlug!),
    enabled: selectedSlug !== null,
  })

  if (chapters.isPending) {
    return (
      <div className="grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <div className="space-y-2">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-7 w-full" />
          ))}
        </div>
        <Skeleton className="h-96 w-full rounded-xl" />
      </div>
    )
  }

  if (!chapters.data || chapters.data.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-slate-300 bg-white p-12 text-center text-sm text-slate-500">
        Documentation has not been generated for this repository yet.
      </p>
    )
  }

  return (
    <div className="grid gap-10 lg:grid-cols-[220px_minmax(0,1fr)]">
      <nav aria-label="Chapters" className="space-y-6 lg:sticky lg:top-24 lg:self-start">
        {chapters.data.map((chapter) => (
          <div key={chapter.id}>
            <p className="px-3 text-[11px] font-semibold tracking-[0.14em] text-slate-400 uppercase">
              {chapter.title}
            </p>
            <ul className="mt-1.5">
              {chapter.sections.map((s) => {
                const isActive = s.slug === selectedSlug
                return (
                  <li key={s.slug}>
                    <button
                      onClick={() => setActiveSection(s.slug)}
                      className={cn(
                        "w-full border-l-2 px-3 py-1.5 text-left text-[14px] transition-colors",
                        isActive
                          ? "border-emerald-600 font-medium text-slate-900"
                          : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-900",
                      )}
                    >
                      {s.title}
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </nav>

      <article className="min-w-0">
        {section.isPending || !section.data ? (
          <div className="max-w-[70ch] space-y-3 pt-1">
            {[0, 1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-5 w-full" />
            ))}
          </div>
        ) : section.data.content_md.trim() === "" ? (
          <p className="max-w-[70ch] rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
            This section is queued for writing. Trigger a re-sync once your API quota resets.
          </p>
        ) : (
          <>
            <header className="mb-8 max-w-[70ch]">
              <h2 className="text-[26px] font-bold leading-snug tracking-tight text-slate-900">
                {section.data.title}
              </h2>
              <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                <span className="font-mono">@ {section.data.generated_at_commit.slice(0, 10)}</span>
                <span>·</span>
                <span>{section.data.chapter_title}</span>
              </p>

              {section.data.state === "stale" && (
                <p className="mt-4 flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
                  <Clock3 className="mt-0.5 h-4 w-4 shrink-0" />
                  The code has moved since this was written — a refresh is queued.
                </p>
              )}
              {section.data.low_confidence && (
                <p className="mt-4 flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  Some claims here could not be fully verified against the source.
                </p>
              )}
            </header>

            <CitedMarkdown content={section.data.content_md} showReferences />
          </>
        )}
      </article>
    </div>
  )
}
