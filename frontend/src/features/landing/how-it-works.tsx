const STEPS = [
  {
    no: '01',
    title: 'Connect your repository',
    desc: 'Install the GitHub App or upload an archive. CodeAtlas indexes the default branch and writes the first full documentation set.',
  },
  {
    no: '02',
    title: 'Push as usual',
    desc: 'Every push to the default branch enqueues an update. Diffs resolve changed files, content hashes decide what re-embeds, and only affected sections are rewritten.',
  },
  {
    no: '03',
    title: 'Trust what you read',
    desc: 'Docs and answers cite exact lines at a named commit, with a confidence label attached. When something cannot be verified, it is not published.',
  },
]

export function HowItWorks() {
  return (
    <section id="how-it-works" className="scroll-mt-20">
      <div className="mx-auto max-w-6xl px-5 py-24 sm:px-8">
        <div className="max-w-2xl">
          <h2 className="text-[clamp(1.9rem,3.2vw,2.6rem)] font-bold tracking-tight text-slate-900">
            How it works
          </h2>
          <p className="mt-4 text-lg leading-relaxed text-slate-600">
            Three moves from repository to documentation that stays current.
          </p>
        </div>

        <ol className="mt-14 grid gap-10 md:grid-cols-3 md:gap-8">
          {STEPS.map((step) => (
            <li key={step.no} className="border-t-2 border-emerald-600/70 pt-6">
              <p className="font-mono text-sm font-medium text-emerald-700">{step.no}</p>
              <h3 className="mt-2 text-lg font-semibold tracking-tight text-slate-900">
                {step.title}
              </h3>
              <p className="mt-2.5 text-[15px] leading-relaxed text-slate-600">{step.desc}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
