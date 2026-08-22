import { useMemo } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { cn } from "@/lib/utils"

const CITATION_RE = /\[\[(?:[a-z]+:)?([^\][\s:]+):(\d+)-(\d+)\]\]/g

export interface Citation {
  path: string
  start_line: number
  end_line: number
}

/**
 * Replaces [[path:start-end]] markers with markdown links pointing at
 * #cite-<n> anchors so citations stay INLINE inside paragraphs, then renders
 * the result, intercepting those links as numbered superscript chips.
 */
export function CitedMarkdown({
  content,
  className,
  showReferences = false,
}: {
  content: string
  className?: string
  showReferences?: boolean
}) {
  const { markdown, references } = useMemo(() => {
    const refs: Citation[] = []
    const transformed = content.replace(CITATION_RE, (_match, path, start, end) => {
      const citation: Citation = {
        path,
        start_line: Number(start),
        end_line: Number(end),
      }
      let n = refs.findIndex(
        (c) =>
          c.path === citation.path &&
          c.start_line === citation.start_line &&
          c.end_line === citation.end_line,
      )
      if (n === -1) {
        refs.push(citation)
        n = refs.length - 1
      }
      return `[${n + 1}](#cite-${n + 1})`
    })
    return { markdown: transformed, references: refs }
  }, [content])

  return (
    <div className={cn("space-y-4 text-[15px] leading-[1.8] text-slate-700", className)}>
      <MarkdownWithOverrides markdown={markdown} />
      {showReferences && references.length > 0 && (
        <footer className="mt-10 border-t border-slate-100 pt-5">
          <p className="text-xs font-semibold tracking-wide text-slate-400 uppercase">
            References
          </p>
          <ol className="mt-3 space-y-1.5">
            {references.map((c, i) => (
              <li key={i} id={`cite-${i + 1}`} className="flex items-baseline gap-3 text-sm">
                <span className="inline-flex h-4 w-4 shrink-0 translate-y-0.5 items-center justify-center rounded border border-emerald-200 bg-emerald-50 font-mono text-[10px] text-emerald-800">
                  {i + 1}
                </span>
                <span className="font-mono text-[12.5px] text-slate-600">
                  {c.path}
                  <span className="text-slate-400">
                    :
                    {c.start_line}
                    –
                    {c.end_line}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </footer>
      )}
    </div>
  )
}

function MarkdownWithOverrides({ markdown }: { markdown: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        a: ({ href, children }) => {
          if (href?.startsWith("#cite-")) {
            return (
              <sup>
                <a
                  href={href}
                  onClick={(e) => {
                    e.preventDefault()
                    document.getElementById(href.slice(1))?.scrollIntoView({ behavior: "smooth" })
                  }}
                  className="mx-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded border border-emerald-200 bg-emerald-50 px-1 font-mono text-[10px] leading-none text-emerald-800 transition-colors hover:bg-emerald-100"
                  title="Jump to reference"
                >
                  {children}
                </a>
              </sup>
            )
          }
          return (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="text-emerald-700 underline underline-offset-2 hover:text-emerald-800"
            >
              {children}
            </a>
          )
        },
        h1: ({ children }) => (
          <h2 className="mb-3 mt-8 text-xl font-semibold tracking-tight text-slate-900">
            {children}
          </h2>
        ),
        h2: ({ children }) => (
          <h3 className="mb-2.5 mt-7 text-[17px] font-semibold tracking-tight text-slate-900">
            {children}
          </h3>
        ),
        h3: ({ children }) => (
          <h4 className="mb-2 mt-5 text-[15px] font-semibold text-slate-900">{children}</h4>
        ),
        p: ({ children }) => <p className="leading-[1.8]">{children}</p>,
        ul: ({ children }) => <ul className="list-disc space-y-1 pl-5">{children}</ul>,
        ol: ({ children }) => <ol className="list-decimal space-y-1 pl-5">{children}</ol>,
        strong: ({ children }) => <strong className="font-semibold text-slate-900">{children}</strong>,
        blockquote: ({ children }) => (
          <blockquote className="border-l-2 border-emerald-300 pl-4 italic text-slate-600">
            {children}
          </blockquote>
        ),
        pre: ({ children }) => (
          <div className="my-4 overflow-hidden rounded-xl border border-slate-200 bg-slate-50">
            <pre className="overflow-x-auto p-4 font-mono text-[12.5px] leading-6 text-slate-800">
              {children}
            </pre>
          </div>
        ),
        code: ({ className, children }) => {
          const isBlock = typeof className === "string" && className.startsWith("language-")
          if (isBlock || String(children).includes("\n")) return <code>{children}</code>
          return (
            <code className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[13px] text-emerald-800">
              {children}
            </code>
          )
        },
      }}
    >
      {markdown}
    </ReactMarkdown>
  )
}
