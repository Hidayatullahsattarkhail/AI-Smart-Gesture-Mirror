import { ChevronRight, Plus, ScanFace, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, asList } from '../../lib/api'
import type { UserProfile } from '../../lib/types'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Spinner } from '../ui'

export function ProfilesTab({ onOpen }: { onOpen?: (user: UserProfile) => void }) {
  const [users, setUsers] = useState<UserProfile[] | null>(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const data = await api.get<unknown>('/api/users')
      setUsers(asList<UserProfile>(data, 'users'))
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load profiles')
      setUsers((u) => u ?? [])
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    setBusy(true)
    try {
      await api.post('/api/users', { name: name.trim() })
      setName('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add profile')
    } finally {
      setBusy(false)
    }
  }

  const remove = async (u: UserProfile) => {
    if (!confirm(`Remove ${u.name}? Their layout, notes and memory go too.`)) return
    setUsers((list) => list?.filter((x) => x.id !== u.id) ?? null)
    try {
      await api.del(`/api/users/${u.id}`)
    } catch {
      await load()
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>Add a person</SectionTitle>
        <form onSubmit={add} className="flex gap-2">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name" dir="auto" />
          <Button type="submit" variant="primary" loading={busy} aria-label="Add profile">
            <Plus className="h-4 w-4" />
          </Button>
        </form>
        <ErrorText>{error}</ErrorText>
      </Card>

      <Card>
        <SectionTitle>People</SectionTitle>
        {users === null ? (
          <Spinner />
        ) : users.length === 0 ? (
          <Empty>No profiles yet. Add the people who use this mirror.</Empty>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {users.map((u) => (
              <li key={u.id} className="flex items-center gap-3 py-3" style={{ borderBottom: '1px solid var(--border)' }}>
                <button
                  type="button"
                  onClick={() => onOpen?.(u)}
                  data-testid={`profile-${u.id}`}
                  className="flex flex-1 items-center gap-3 text-left"
                >
                  <div
                    className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-base font-medium"
                    style={{ background: 'var(--card-strong)', border: '1px solid var(--border)' }}
                  >
                    {u.name.slice(0, 1).toUpperCase()}
                  </div>
                  <div className="flex-1">
                    <div className="text-base" dir="auto">
                      {u.name}
                    </div>
                    <div className="flex items-center gap-1 text-xs" style={{ color: u.face_count ? 'var(--accent)' : 'var(--faint)' }}>
                      <ScanFace className="h-3 w-3" />
                      {u.face_count ? `${u.face_count} face samples` : 'No face enrolled · tap to enrol'}
                    </div>
                  </div>
                  <ChevronRight className="h-4 w-4" style={{ color: 'var(--faint)' }} />
                </button>
                <button
                  type="button"
                  onClick={() => void remove(u)}
                  aria-label="Delete profile"
                  className="p-1"
                  style={{ color: 'var(--faint)' }}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs" style={{ color: 'var(--faint)' }}>
          Tap a person to enrol their face, set their language, and see what the mirror remembers about them.
        </p>
      </Card>
    </div>
  )
}
