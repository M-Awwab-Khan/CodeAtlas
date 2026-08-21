import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/')({
  component: HomePage,
})

function HomePage() {
  return (
    <section className="flex flex-col items-center gap-6 py-24 text-center">
      <h1 className="max-w-3xl text-4xl font-bold tracking-tight text-balance sm:text-5xl">
        Documentation and search that stay in sync with your code
      </h1>
      <p className="max-w-2xl text-lg text-neutral-400">
        CodeAtlas ingests a repository and maintains a citation-verified
        documentation corpus and a hybrid retrieval index, incrementally kept
        consistent with the default branch.
      </p>
      {/* TODO: CTA to connect a repository lands with the repositories feature */}
      <div className="flex items-center gap-4 text-sm text-neutral-500">
        <span className="rounded-full border border-neutral-800 px-3 py-1">
          Scaffold ready
        </span>
        <span>Implementation coming up</span>
      </div>
    </section>
  )
}
