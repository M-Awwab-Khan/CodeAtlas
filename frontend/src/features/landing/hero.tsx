import { Badge } from '@/components/ui/badge'
import { EnlistForm } from './enlist-form'

function CitationChip({ children }: { children: string }) {
  return (
    <Badge
      variant="outline"
      className="mx-0.5 translate-y-[-1px] gap-0 rounded-md border-emerald-200 bg-emerald-50 px-1.5 py-px font-mono text-[11px] leading-5 font-normal text-emerald-800"
    >
      {children}
    </Badge>
  )
}

const CODE_LINES = [
  'async verifyToken(raw: string) {',
  '  const digest = sha256(normalize(raw))',
  '  if (await this.throttle.blocked(digest))',
  '    throw new RateLimited(retryAfter())',
  '  const claims = jwt.decode(raw, this.keys)',
  '  return this.repo.hydrate(claims.sub)',
  '}',
]

const CHAT_CITATIONS = ['auth/service.ts:44–46', 'lib/throttle.ts:12–28', 'docs/auth/sessions']

function ProductPanel() {
  return (
    <div className="relative mx-auto mt-14 max-w-5xl">
      <div className="animate-rise-in overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_30px_70px_-24px_rgba(15,23,42,0.28)]">
        <div className="flex items-center gap-3 border-b border-slate-200 bg-slate-50 px-4 py-2.5">
          <div className="flex gap-1.5" aria-hidden>
            <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
            <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
            <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
          </div>
          <Badge
            variant="outline"
            className="ml-1 hidden gap-1.5 border-slate-200 bg-white px-2.5 py-1 text-[12px] font-medium text-slate-600 sm:inline-flex"
          >
            <svg viewBox="0 0 16 16" className="h-3.5 w-3.5 text-slate-400" aria-hidden>
              <path
                d="M4 3.5v9M12 3.5v9M4 8h8"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
              />
            </svg>
            acme/api · main
          </Badge>
          <Badge className="ml-auto gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11.5px] font-medium text-emerald-700 hover:bg-emerald-50">
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
              <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-500" />
            </span>
            Synced · commit 9f31c2a
          </Badge>
        </div>

        <div className="grid md:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] md:divide-x md:divide-slate-200">
          <div className="p-6 sm:p-8">
            <p className="text-[12px] text-slate-400">
              Docs <span className="mx-1">/</span> Authentication <span className="mx-1">/</span>{' '}
              Sessions
            </p>
            <h3 className="mt-3 text-[19px] font-semibold tracking-tight text-slate-900">
              Sessions and refresh rotation
            </h3>
            <p className="mt-1 flex items-center gap-1.5 text-[12px] text-slate-500">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" aria-hidden />
              Current at commit 9f31c2a
            </p>
            <p className="mt-4 text-[13.5px] leading-relaxed text-slate-600">
              Login issues an access token alongside a rotating refresh family. Attempts are
              throttled per IP with a sliding window
              <CitationChip>auth/service.ts:44–46</CitationChip> before credentials are checked,
              and reuse of a rotated token revokes the entire family rather than one session.
            </p>
            <div className="mt-5 overflow-hidden rounded-xl bg-slate-950">
              <pre className="overflow-x-auto p-4 font-mono text-[11.5px] leading-6 text-slate-300">
                {CODE_LINES.map((line, i) => (
                  <span key={i} className="grid grid-cols-[1.75rem_1fr]">
                    <span className="select-none text-right text-slate-600">{i + 42}</span>
                    <span className="pl-3">{line}</span>
                  </span>
                ))}
              </pre>
              <p className="border-t border-slate-800 px-4 py-2 font-mono text-[10.5px] tracking-wide text-slate-500">
                EXCERPT — auth/service.ts L42–48
              </p>
            </div>
          </div>

          <div className="flex flex-col border-t border-slate-200 bg-slate-50/60 p-6 sm:p-8 md:border-t-0">
            <p className="text-[12px] font-medium tracking-wide text-slate-400 uppercase">Chat</p>
            <div className="mt-4 flex justify-end">
              <p className="max-w-[85%] rounded-2xl rounded-br-md bg-slate-900 px-3.5 py-2 text-[13px] text-white">
                How does login throttle attempts?
              </p>
            </div>
            <div className="mt-4 text-[13px] leading-relaxed text-slate-700">
              <p>
                Attempts are throttled per IP using a sliding window checked before credential
                verification<CitationChip>auth/service.ts:44–46</CitationChip>. The limiter keeps
                counters in Redis with a fifteen-minute reset
                <CitationChip>lib/throttle.ts:12–28</CitationChip>.
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {CHAT_CITATIONS.map((c) => (
                  <CitationChip key={c}>{c}</CitationChip>
                ))}
              </div>
              <div className="mt-3.5 flex items-center gap-2">
                <Badge className="rounded-md bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100">
                  Grounded
                </Badge>
                <span className="text-[11.5px] text-slate-400">answered at 9f31c2a</span>
              </div>
            </div>
            <div className="mt-auto pt-6">
              <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 shadow-xs">
                <span className="flex-1 text-[13px] text-slate-400">Ask about acme/api…</span>
                <svg viewBox="0 0 16 16" className="h-4 w-4 text-emerald-600" aria-hidden>
                  <path
                    d="M2 8l12-6-4 6 4 6z"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.5"
                    strokeLinejoin="round"
                  />
                </svg>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="animate-fade-in absolute -bottom-7 left-1/2 w-max max-w-[92%] -translate-x-1/2 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-[0_16px_40px_-12px_rgba(15,23,42,0.3)]">
        <p className="flex items-center gap-2 text-[12.5px] text-slate-600">
          <span
            className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-emerald-100 text-emerald-700"
            aria-hidden
          >
            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5">
              <path d="M7 1L3 7h2.5L5 11l4-6H6.5z" fill="currentColor" />
            </svg>
          </span>
          <span className="font-medium text-slate-900">Push received</span>
          <span className="font-mono text-[11px] text-slate-400">e4a72f0 → 9f31c2a</span>
          <span className="hidden text-slate-300 sm:inline">·</span>
          <span>
            <strong className="font-semibold text-slate-900">1</strong> chunk embedded ·{' '}
            <strong className="font-semibold text-slate-900">487</strong> reused ·{' '}
            <strong className="font-semibold text-slate-900">2</strong> sections updated
          </span>
        </p>
      </div>
    </div>
  )
}

export function Hero() {
  return (
    <section id="top" className="relative overflow-hidden">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-[480px] bg-gradient-to-b from-emerald-50/80 to-transparent"
      />
      <div className="mx-auto max-w-6xl px-5 pt-16 pb-24 sm:px-8 lg:pt-24">
        <div className="mx-auto max-w-3xl text-center">
          <h1 className="text-[clamp(2.5rem,5.6vw,3.9rem)] font-bold leading-[1.06] tracking-[-0.03em] text-balance text-slate-900">
            Documentation that keeps up with your code.
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-slate-600">
            CodeAtlas turns your repository into chaptered documentation and a searchable index —
            then updates them incrementally on every push, with every citation verified against the
            exact lines it references.
          </p>
          <div className="mx-auto mt-9 max-w-md">
            <EnlistForm />
          </div>
          <p className="mt-4 text-[13px] text-slate-500">
            Private beta · GitHub first · No credit card
          </p>
        </div>

        <ProductPanel />

        <p className="mt-16 text-center text-[12px] text-slate-400">
          Synthetic preview — authored from the CodeAtlas specification.
        </p>
      </div>
    </section>
  )
}
