import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

type FormState = { kind: 'idle' } | { kind: 'submitting' } | { kind: 'done' }

export function EnlistForm({ compact = false }: { compact?: boolean }) {
  const [email, setEmail] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [form, setForm] = useState<FormState>({ kind: 'idle' })

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!EMAIL_RE.test(email)) {
      setError('Enter an email like ada@lovelace.dev')
      return
    }
    setError(null)
    setForm({ kind: 'submitting' })
    window.setTimeout(() => setForm({ kind: 'done' }), 700)
  }

  const ids = {
    email: `enlist-email${compact ? '-c' : ''}`,
    error: `enlist-error${compact ? '-c' : ''}`,
  }

  if (form.kind === 'done') {
    return (
      <div
        className="flex items-center gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3.5"
        aria-live="polite"
      >
        <svg viewBox="0 0 20 20" className="h-5 w-5 shrink-0 text-emerald-600" aria-hidden>
          <circle cx="10" cy="10" r="9" fill="currentColor" opacity="0.15" />
          <path
            d="M6 10.5l2.6 2.6L14 7.5"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <p className={cn('text-slate-700', compact ? 'text-sm' : 'text-base')}>
          You're on the list — we'll email you when enrollment opens.
        </p>
      </div>
    )
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="w-full">
      <div className="flex flex-col gap-2.5 sm:flex-row">
        <label className="sr-only" htmlFor={ids.email}>
          Email address
        </label>
        <Input
          id={ids.email}
          type="email"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value)
            if (error) setError(null)
          }}
          placeholder="ada@lovelace.dev"
          disabled={form.kind === 'submitting'}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? ids.error : undefined}
          className={cn(
            'h-12 flex-1 border-slate-300 bg-white px-4 text-[15px] shadow-xs',
            'placeholder:text-slate-400',
            error && 'border-red-400 focus-visible:border-red-400 focus-visible:ring-red-400/20',
          )}
        />
        <Button
          type="submit"
          disabled={form.kind === 'submitting'}
          className="h-12 shrink-0 rounded-lg px-5 text-[15px]"
        >
          {form.kind === 'submitting' ? 'Adding you…' : 'Join the waitlist'}
        </Button>
      </div>
      {error && (
        <p id={ids.error} role="alert" className="mt-2 text-sm text-red-600">
          {error}
        </p>
      )}
    </form>
  )
}
