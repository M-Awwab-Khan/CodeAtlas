import { useState } from "react"
import type { FormEvent } from "react"
import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api-client"
import { cn } from "@/lib/utils"

const SOURCE_TONE: Record<string, string> = {
  dense: "text-sky-700 bg-sky-50",
  lexical: "text-violet-700 bg-violet-50",
  both: "text-emerald-700 bg-emerald-50",
}

function Excerpt({ content, startLine }: { content: string; startLine: number }) {
  const lines = content.replace(/\n$/, "").split("\n")
  return (
    <div className="overflow-hidden border-t border-slate-100">
      <pre className="overflow-x-auto py-3 font-mono text-[12px] leading-6 text-slate-800">
        {lines.map((line, i) => (
          <span key={i} className="grid grid-cols-[3.25rem_1fr]">
            <span className="select-none pr-3 text-right text-slate-300">{startLine + i}</span>
            <span className="whitespace-pre">{line || " "}</span>
          </span>
        ))}
      </pre>
    </div>
  )
}

export function SearchTab({ repoId }: { repoId: string }) {
  const [query, setQuery] = useState("")
  const [submitted, setSubmitted] = useState("")

  const search = useQuery({
    queryKey: ["search", repoId, submitted],
    queryFn: () => api.search(repoId, submitted, 20),
    enabled: submitted.length > 0,
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSubmitted(query.trim())
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <form onSubmit={handleSubmit} className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-3 py-2 shadow-xs transition-colors focus-within:border-emerald-500 focus-within:ring-4 focus-within:ring-emerald-500/10">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search this codebase…"
          className="min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-slate-400"
        />
        <button
          type="submit"
          disabled={!query.trim()}
          className="rounded-lg bg-emerald-600 px-3.5 py-1.5 text-sm font-medium text-white transition-colors hover:bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-400"
        >
          Search
        </button>
      </form>

      {submitted && search.isPending && (
        <p className="py-8 text-center text-sm text-slate-400">Searching…</p>
      )}

      {submitted && !search.isPending && (
        <p className="text-sm text-slate-500">
          {search.data?.hits.length ?? 0} results
          <span className="mx-1.5 text-slate-300">·</span>
          <span className="font-mono text-xs">“{submitted}”</span>
        </p>
      )}

      <div className="space-y-5">
        {search.data?.hits.map((hit) => (
          <article key={hit.chunk_key} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            <header className="flex flex-wrap items-center gap-x-2 gap-y-1 px-4 pt-3 pb-2.5 sm:px-5">
              <span className="font-mono text-[13px] font-medium text-slate-900">
                {hit.file_path}
                <span className="text-slate-400">:{hit.start_line}–{hit.end_line}</span>
              </span>
              {hit.symbol_path && (
                <span className="hidden font-mono text-[11px] text-slate-400 sm:inline">
                  · {hit.symbol_path}
                </span>
              )}
              <span className="ml-auto flex items-center gap-2">
                <span
                  className={cn(
                    "rounded-md px-2 py-0.5 text-[10.5px] font-medium tracking-wide uppercase",
                    SOURCE_TONE[hit.retrieval_source] ?? "bg-slate-100 text-slate-600",
                  )}
                >
                  {hit.retrieval_source}
                </span>
              </span>
            </header>
            <Excerpt content={hit.content} startLine={hit.start_line} />
          </article>
        ))}
      </div>

      {submitted && !search.isPending && search.data?.hits.length === 0 && (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-12 text-center text-sm text-slate-500">
          Nothing matched — retrieval is semantic and lexical, so try rewording.
        </p>
      )}
    </div>
  )
}
