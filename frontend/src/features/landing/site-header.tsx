import { Button } from '@/components/ui/button'

const NAV = [
  { href: '#how-it-works', label: 'How it works' },
  { href: '#features', label: 'Features' },
]

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/85 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-6 px-5 sm:px-8">
        <a href="#top" className="text-[17px] font-semibold tracking-tight text-slate-900">
          Code<span className="text-emerald-600">Atlas</span>
        </a>
        <nav aria-label="Main" className="hidden items-center gap-8 md:flex">
          {NAV.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="text-[14.5px] font-medium text-slate-600 transition-colors hover:text-slate-900"
            >
              {item.label}
            </a>
          ))}
        </nav>
        <Button render={<a href="#waitlist" />} className="h-9 rounded-lg px-4 text-sm font-semibold shadow-xs">
          Join the waitlist
        </Button>
      </div>
    </header>
  )
}
