import { motion } from 'framer-motion'
import { QrCode, Smartphone } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api, setToken } from '../lib/api'
import { Button, Card, ErrorText, Input } from './ui'

interface Props {
  onPaired: (token: string) => void
}

export function PairScreen({ onPaired }: Props) {
  const params = new URLSearchParams(location.search)
  const [code, setCode] = useState(params.get('pair') ?? '')
  const [label, setLabel] = useState('My phone')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const fromQr = !!params.get('pair')

  useEffect(() => {
    document.title = 'Pair · Smart Mirror'
  }, [])

  const submit = async (e?: FormEvent) => {
    e?.preventDefault()
    if (code.trim().length < 4) {
      setError('Enter the code shown on the mirror.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const res = await api.post<{ token: string; label?: string }>('/api/pair/claim', {
        code: code.trim(),
        label: label.trim() || 'My phone',
      })
      setToken(res.token)
      history.replaceState(null, '', '/app')
      onPaired(res.token)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Pairing failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-6 py-10">
      <motion.div
        className="w-full max-w-sm"
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
      >
        <div className="mb-8 flex flex-col items-center text-center">
          <div
            className="mb-4 flex h-16 w-16 items-center justify-center rounded-3xl"
            style={{ background: 'var(--card-strong)', border: '1px solid var(--border)' }}
          >
            <Smartphone className="h-8 w-8" style={{ color: 'var(--accent)' }} />
          </div>
          <h1 className="text-2xl font-light">Pair with your mirror</h1>
          <p className="mt-2 text-sm" style={{ color: 'var(--muted)' }}>
            {fromQr
              ? 'Give this phone a name and you are in.'
              : 'Open the pairing card on the mirror and enter its code, or scan the QR code with your camera.'}
          </p>
        </div>

        <Card>
          <form onSubmit={submit} className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5 text-xs" style={{ color: 'var(--faint)' }}>
              Mirror code
              <Input
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="6-digit code"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                className="text-center text-2xl tracking-[0.5em]"
                readOnly={fromQr}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-xs" style={{ color: 'var(--faint)' }}>
              This phone's name
              <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="My phone" />
            </label>
            <Button type="submit" variant="primary" loading={busy} className="mt-1">
              <QrCode className="h-4 w-4" /> Pair this phone
            </Button>
            <ErrorText>{error}</ErrorText>
          </form>
        </Card>
      </motion.div>
    </div>
  )
}
