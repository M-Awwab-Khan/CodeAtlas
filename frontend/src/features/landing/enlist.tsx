import { EnlistForm } from './enlist-form'

export function WaitlistSection() {
  return (
    <section id="waitlist" className="scroll-mt-20 border-t border-slate-200 bg-slate-50">
      <div className="mx-auto max-w-xl px-5 py-24 text-center sm:px-8">
        <h2 className="text-[clamp(1.9rem,3.4vw,2.6rem)] font-bold tracking-tight text-slate-900">
          Get early access
        </h2>
        <p className="mt-4 text-lg leading-relaxed text-slate-600">
          The beta opens repository by repository. Leave your email and we'll send an invite when
          yours is ready.
        </p>
        <div className="mt-8 text-left">
          <EnlistForm compact />
        </div>
        <p className="mt-5 text-[13px] text-slate-500">
          We'll only email you about the beta. Nothing else.
        </p>
      </div>
    </section>
  )
}
