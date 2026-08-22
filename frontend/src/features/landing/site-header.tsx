
const NAV = [
  { href: '#how-it-works', label: 'How it works' },
  { href: '#features', label: 'Features' },
]

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/85 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5 sm:px-8">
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
          <a
            href="/login"
            className="text-[14.5px] font-medium text-slate-600 transition-colors hover:text-slate-900"
          >
            Sign in
          </a>
        </nav>
        <a
          href="/app"
          className="rounded-lg bg-emerald-600 px-4 py-2 text-[14px] font-semibold text-white shadow-sm transition-colors hover:bg-emerald-700"
        >
          Open the atlas
        </a>
      </div>
    </header>
  )
}
