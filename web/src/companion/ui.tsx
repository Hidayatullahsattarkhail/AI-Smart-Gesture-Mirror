import { Loader2 } from 'lucide-react'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react'

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`glass rounded-2xl p-4 ${className}`}>{children}</div>
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h2 className="text-xs font-medium uppercase tracking-[0.2em]" style={{ color: 'var(--faint)' }}>
        {children}
      </h2>
      {right}
    </div>
  )
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'ghost' | 'danger'
  loading?: boolean
}

export function Button({ variant = 'ghost', loading, className = '', children, disabled, ...rest }: ButtonProps) {
  const base =
    'inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium transition active:scale-[0.98] disabled:opacity-40 disabled:active:scale-100'
  const styles: Record<string, string> = {
    primary: 'accent-bg text-black',
    ghost: 'border text-[var(--text)]',
    danger: 'border text-[var(--danger)]',
  }
  return (
    <button
      className={`${base} ${styles[variant]} ${className}`}
      style={variant !== 'primary' ? { borderColor: 'var(--border-strong)', background: 'var(--card)' } : undefined}
      disabled={disabled || loading}
      {...rest}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  )
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  const { className = '', ...rest } = props
  return (
    <input
      className={`w-full rounded-xl px-3.5 py-2.5 text-base outline-none placeholder:text-[var(--faint)] focus:ring-2 ${className}`}
      style={{ background: 'var(--card-strong)', border: '1px solid var(--border)', color: 'var(--text)' }}
      {...rest}
    />
  )
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  const { className = '', ...rest } = props
  return (
    <select
      className={`w-full rounded-xl px-3.5 py-2.5 text-base outline-none ${className}`}
      style={{ background: 'var(--card-strong)', border: '1px solid var(--border)', color: 'var(--text)' }}
      {...rest}
    />
  )
}

export function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => onChange(!on)}
      className="flex w-full items-center justify-between py-2.5"
    >
      <span className="text-base">{label}</span>
      <span
        className="relative h-7 w-12 rounded-full transition"
        style={{ background: on ? 'var(--accent)' : 'var(--border-strong)' }}
      >
        <span
          className="absolute top-0.5 h-6 w-6 rounded-full bg-white transition"
          style={{ left: on ? '1.375rem' : '0.125rem' }}
        />
      </span>
    </button>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="py-8 text-center text-sm" style={{ color: 'var(--faint)' }}>
      {children}
    </div>
  )
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null
  return (
    <p className="mt-2 text-sm" style={{ color: 'var(--danger)' }}>
      {children}
    </p>
  )
}

export function Spinner() {
  return (
    <div className="flex justify-center py-8">
      <Loader2 className="h-6 w-6 animate-spin" style={{ color: 'var(--accent)' }} />
    </div>
  )
}
