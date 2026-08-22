export function PrincipleBand() {
  return (
    <section className="border-t border-slate-200">
      <div className="mx-auto max-w-2xl px-5 py-24 text-center sm:px-8">
        <p className="text-[clamp(1.6rem,3vw,2.25rem)] font-semibold leading-snug tracking-tight text-slate-900">
          “Stale-but-correct beats fresh-but-wrong.”
        </p>
        <p className="mx-auto mt-6 max-w-xl leading-relaxed text-slate-600">
          When a sync fails halfway, the previous documentation stays online — clearly stamped with
          the commit it describes. You're never reading confident prose about code that no longer
          exists.
        </p>
        <p className="mt-6 text-sm text-slate-400">The operating principle behind every sync — spec §14</p>
      </div>
    </section>
  )
}
