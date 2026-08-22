const STATS = [
  { value: '<400 ms', label: 'target p95 retrieval latency' },
  { value: '≤60 s', label: 'target sync for a small commit' },
  { value: '100%', label: 'citations verified before storage' },
]

export function StatsStrip() {
  return (
    <section className="border-y border-slate-200 bg-slate-50">
      <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
        <dl className="grid gap-10 text-center sm:grid-cols-3">
          {STATS.map((stat) => (
            <div key={stat.label}>
              <dd className="text-[28px] font-semibold tracking-tight text-slate-900 tabular-nums">
                {stat.value}
              </dd>
              <dt className="mt-1 text-sm text-slate-500">{stat.label}</dt>
            </div>
          ))}
        </dl>
        <p className="mt-8 text-center text-[12px] text-slate-400">
          Engineering targets from the CodeAtlas specification — not shipped benchmarks.
        </p>
      </div>
    </section>
  )
}
