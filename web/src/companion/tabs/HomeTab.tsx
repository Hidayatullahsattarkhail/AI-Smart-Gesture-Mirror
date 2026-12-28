import { Send } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api } from '../../lib/api'
import { isUrdu } from '../../lib/utils'
import { useMirror } from '../../store'
import { Button, Card, ErrorText, Input, SectionTitle } from '../ui'

const CHIPS: { label: string; text: string; prefill?: boolean }[] = [
  { label: 'Time', text: 'what time is it' },
  { label: 'Weather', text: "what's the weather" },
  { label: 'News', text: 'show me the news' },
  { label: 'Calendar', text: "what's on my calendar" },
  { label: 'Play music', text: 'play some music' },
  { label: 'Alarm 7:00', text: 'set an alarm for 7' },
  { label: 'How do I look?', text: 'how do I look' },
  { label: 'Squats ×10', text: "let's do 10 squats" },
  { label: 'Add note', text: 'add note ', prefill: true },
]

export function HomeTab() {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sent, setSent] = useState('')
  const voice = useMirror((s) => s.voice)
  const reply = useMirror((s) => s.reply)
  const transcript = useMirror((s) => s.transcript)
  const status = useMirror((s) => s.systemStatus)
  const persona = useMirror((s) => s.config?.persona_name ?? 'Mirror')

  const say = async (t: string) => {
    if (!t.trim()) return
    setBusy(true)
    setError('')
    try {
      await api.post('/api/say', { text: t.trim() })
      setSent(t.trim())
      setText('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reach the mirror')
    } finally {
      setBusy(false)
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    void say(text)
  }

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>Say to {persona}</SectionTitle>
        <form onSubmit={submit} className="flex gap-2">
          <Input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={`Type what you'd say to ${persona}…`}
            dir="auto"
          />
          <Button type="submit" variant="primary" loading={busy} aria-label="Send">
            <Send className="h-4 w-4" />
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {CHIPS.map((c) => (
            <button
              key={c.label}
              type="button"
              onClick={() => (c.prefill ? setText(c.text) : void say(c.text))}
              className="rounded-full px-3 py-1.5 text-xs"
              style={{ border: '1px solid var(--border-strong)', background: 'var(--card)' }}
            >
              {c.label}
            </button>
          ))}
        </div>
        <ErrorText>{error}</ErrorText>
        {sent && !error && (
          <p className="mt-2 text-xs" style={{ color: 'var(--faint)' }}>
            Sent “{sent}”
          </p>
        )}
      </Card>

      <Card>
        <SectionTitle
          right={
            <span className="text-xs capitalize" style={{ color: 'var(--accent)' }}>
              {voice.state}
            </span>
          }
        >
          Live on the mirror
        </SectionTitle>
        {transcript?.text && (
          <p className="text-sm italic" style={{ color: 'var(--muted)' }} dir="auto">
            “{transcript.text}”
          </p>
        )}
        {reply?.text ? (
          <p
            className={`mt-2 text-lg font-light ${isUrdu(reply.text) ? 'urdu' : ''}`}
            dir="auto"
            style={{ lineHeight: isUrdu(reply.text) ? 1.9 : 1.4 }}
          >
            {reply.display || reply.text}
          </p>
        ) : (
          <p className="text-sm" style={{ color: 'var(--faint)' }}>
            The mirror's last reply will appear here.
          </p>
        )}
      </Card>

      <Card>
        <SectionTitle>Status</SectionTitle>
        <div className="grid grid-cols-3 gap-2 text-center text-xs">
          {(['camera', 'mic', 'ai'] as const).map((k) => {
            const ok = status ? status[k] !== false : undefined
            return (
              <div
                key={k}
                className="rounded-xl py-3"
                style={{ background: 'var(--card-strong)', border: '1px solid var(--border)' }}
              >
                <div
                  className="mx-auto mb-1.5 h-2 w-2 rounded-full"
                  style={{ background: ok === undefined ? 'var(--faint)' : ok ? 'var(--accent)' : 'var(--danger)' }}
                />
                <div className="uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
                  {k === 'ai' ? 'AI' : k}
                </div>
              </div>
            )
          })}
        </div>
      </Card>
    </div>
  )
}
