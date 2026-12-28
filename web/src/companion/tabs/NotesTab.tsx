import { Check, Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, asList } from '../../lib/api'
import type { Note } from '../../lib/types'
import { useMirror } from '../../store'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Spinner } from '../ui'

export function NotesTab() {
  const [notes, setNotes] = useState<Note[] | null>(null)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const version = useMirror((s) => s.dataVersion)

  const load = useCallback(async () => {
    try {
      const data = await api.get<unknown>('/api/notes')
      setNotes(asList<Note>(data, 'notes'))
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load notes')
      setNotes((n) => n ?? [])
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load, version])

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim()) return
    setBusy(true)
    try {
      await api.post('/api/notes', { text: text.trim() })
      setText('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add note')
    } finally {
      setBusy(false)
    }
  }

  const toggle = async (n: Note) => {
    setNotes((list) => list?.map((x) => (x.id === n.id ? { ...x, done: !x.done } : x)) ?? null)
    try {
      await api.patch(`/api/notes/${n.id}`, { done: !n.done })
    } catch {
      await load()
    }
  }

  const remove = async (n: Note) => {
    setNotes((list) => list?.filter((x) => x.id !== n.id) ?? null)
    try {
      await api.del(`/api/notes/${n.id}`)
    } catch {
      await load()
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <form onSubmit={add} className="flex gap-2">
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="New note…" dir="auto" />
          <Button type="submit" variant="primary" loading={busy} aria-label="Add note">
            <Plus className="h-4 w-4" />
          </Button>
        </form>
        <ErrorText>{error}</ErrorText>
      </Card>

      <Card>
        <SectionTitle right={notes ? <span style={{ color: 'var(--faint)' }}>{notes.length}</span> : null}>
          Notes
        </SectionTitle>
        {notes === null ? (
          <Spinner />
        ) : notes.length === 0 ? (
          <Empty>No notes yet. Add one above or say “Hey Mirror, add a note”.</Empty>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {notes.map((n) => (
              <li
                key={n.id}
                className="flex items-center gap-3 py-3"
                style={{ borderBottom: '1px solid var(--border)' }}
              >
                <button
                  type="button"
                  onClick={() => void toggle(n)}
                  aria-label={n.done ? 'Mark not done' : 'Mark done'}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full"
                  style={{
                    border: `1px solid ${n.done ? 'var(--border-strong)' : 'var(--accent)'}`,
                    background: n.done ? 'var(--border-strong)' : 'transparent',
                  }}
                >
                  {n.done && <Check className="h-3.5 w-3.5" />}
                </button>
                <span
                  dir="auto"
                  className="flex-1 text-base"
                  style={{
                    textDecoration: n.done ? 'line-through' : 'none',
                    color: n.done ? 'var(--faint)' : 'var(--text)',
                  }}
                >
                  {n.text}
                </span>
                <button
                  type="button"
                  onClick={() => void remove(n)}
                  aria-label="Delete note"
                  className="p-1"
                  style={{ color: 'var(--faint)' }}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
