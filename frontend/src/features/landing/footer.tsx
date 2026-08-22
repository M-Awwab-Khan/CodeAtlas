import { Separator } from '@/components/ui/separator'

const LINKS = [
  { href: '#how-it-works', label: 'How it works' },
  { href: '#features', label: 'Features' },
  { href: '#waitlist', label: 'Waitlist' },
]

export function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
        <div className="flex flex-col gap-10 md:flex-row md:items-start md:justify-between">
          <div>
            <p className="text-[17px] font-semibold tracking-tight text-slate-900">
              Code<span className="text-emerald-600">Atlas</span>
            </p>
            <p className="mt-2.5 max-w-xs text-sm leading-relaxed text-slate-500">
              Documentation and search kept true to your default branch.
            </p>
          </div>

          <nav aria-label="Footer" className="flex flex-col gap-2.5">
            {LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                className="text-sm text-slate-600 transition-colors hover:text-slate-900"
              >
                {link.label}
              </a>
            ))}
          </nav>
        </div>

        <Separator className="my-8 bg-slate-200" />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[12.5px] text-slate-400">© 2026 CodeAtlas. All demonstrations are synthetic and labeled.</p>
          <p className="font-mono text-[11px] text-slate-400">Private beta</p>
        </div>
      </div>
    </footer>
  )
}
