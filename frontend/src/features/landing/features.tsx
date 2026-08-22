import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

function Cell({
  title,
  desc,
  className,
  children,
}: {
  title: string
  desc: string
  className?: string
  children: ReactNode
}) {
  return (
    <Card className={cn('gap-4 border-slate-200 shadow-xs', className)}>
      <CardHeader>
        <CardTitle className="text-[17px] tracking-tight">{title}</CardTitle>
        <CardDescription className="text-sm leading-relaxed text-slate-600">{desc}</CardDescription>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

function VerifiedCitationsDemo() {
  return (
    <div className="space-y-2.5">
      <div className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-[12.5px]">
        <svg viewBox="0 0 14 14" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-500" aria-hidden>
          <path d="M3.5 3.5l7 7M10.5 3.5l-7 7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
        <p className="font-mono text-slate-600 line-through decoration-red-400">auth/payment.ts:999–1001</p>
        <span className="ml-auto shrink-0 font-medium text-red-600">not in manifest — stripped</span>
      </div>
      <div className="flex items-start gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-[12.5px]">
        <svg viewBox="0 0 14 14" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" aria-hidden>
          <path d="M2.5 7.5l3 3 6-6.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <p className="font-mono text-slate-700">auth/service.ts:42–58</p>
        <span className="ml-auto shrink-0 font-medium text-emerald-700">verified @ 9f31c2a</span>
      </div>
    </div>
  )
}

function ReuseBar() {
  return (
    <div>
      <div
        className="flex h-3 w-full overflow-hidden rounded-full bg-slate-100"
        role="img"
        aria-label="487 of 488 chunks reused, one embedded"
      >
        <span className="h-full rounded-l-full bg-emerald-200" style={{ width: '99.8%' }} />
        <span className="h-full flex-1 bg-emerald-600" />
      </div>
      <p className="mt-2.5 font-mono text-[11.5px] text-slate-500">
        487 reused<span className="mx-1.5 text-slate-300">·</span>1 embedded
        <span className="mx-1.5 text-slate-300">·</span>0 API calls for unchanged code
      </p>
    </div>
  )
}

function RetrievalDemo() {
  return (
    <div className="space-y-2">
      <p className="rounded-lg bg-slate-100 px-3 py-2 font-mono text-[11.5px] text-slate-600">
        “how does login throttle attempts?”
      </p>
      <div className="flex flex-wrap gap-1.5">
        <Badge variant="outline" className="rounded-md px-2 py-1 font-mono text-[10.5px] font-normal text-slate-500">
          vector · top 40
        </Badge>
        <Badge variant="outline" className="rounded-md px-2 py-1 font-mono text-[10.5px] font-normal text-slate-500">
          keyword · top 40
        </Badge>
        <Badge className="rounded-md px-2 py-1 font-mono text-[10.5px] font-normal">fused · RRF</Badge>
      </div>
    </div>
  )
}

const CONFIDENCE_ROWS = [
  ['Grounded', 'top score above threshold, citations verified', 'bg-emerald-100 text-emerald-800 hover:bg-emerald-100'],
  ['Partial', 'weak match or some citations failed verification', 'bg-amber-100 text-amber-800 hover:bg-amber-100'],
  ['Ungrounded', 'nothing relevant found — it says so plainly', 'bg-slate-200 text-slate-700 hover:bg-slate-200'],
] as const

function ConfidenceDemo() {
  return (
    <div className="space-y-2">
      {CONFIDENCE_ROWS.map(([label, meaning, tone]) => (
        <div key={label} className="flex items-center gap-3 text-[12.5px]">
          <Badge variant="outline" className={cn('w-24 shrink-0 justify-center rounded-md border-transparent py-1 font-semibold', tone)}>
            {label}
          </Badge>
          <span className="text-slate-500">{meaning}</span>
        </div>
      ))}
    </div>
  )
}

export function FeatureBento() {
  return (
    <section id="features" className="scroll-mt-20 border-y border-slate-200 bg-slate-50">
      <div className="mx-auto max-w-6xl px-5 py-24 sm:px-8">
        <div className="max-w-2xl">
          <h2 className="text-[clamp(1.9rem,3.2vw,2.6rem)] font-bold tracking-tight text-slate-900">
            Built for trust, priced by change.
          </h2>
          <p className="mt-4 text-lg leading-relaxed text-slate-600">
            The two things AI documentation always gets wrong — invented sources and runaway costs —
            are the two things CodeAtlas treats as hard constraints.
          </p>
        </div>

        <div className="mt-14 grid gap-5 md:grid-cols-3">
          <Cell
            title="Verified citations"
            desc="Every claim ships with a file and line range. Before anything is stored, each reference is checked against the indexed commit. Fabrications are stripped, not shipped."
            className="md:col-span-2"
          >
            <VerifiedCitationsDemo />
          </Cell>
          <Cell
            title="Incremental updates"
            desc="Chunks carry stable identities and content hashes. Cost tracks what changed — never repository size."
          >
            <ReuseBar />
          </Cell>
          <Cell
            title="Hybrid retrieval"
            desc="Dense vectors and Postgres full-text search run in one query, fused by reciprocal rank and widened along the symbol graph."
          >
            <RetrievalDemo />
          </Cell>
          <Cell
            title="Grounded chat"
            desc="Answers stream with a mechanically assigned confidence label — and when context is missing, CodeAtlas says so instead of guessing."
            className="md:col-span-2"
          >
            <ConfidenceDemo />
          </Cell>
        </div>
      </div>
    </section>
  )
}
