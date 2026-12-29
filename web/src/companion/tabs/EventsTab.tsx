import { Plus, Repeat, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, asList } from '../../lib/api'
import type { CalendarEvent } from '../../lib/types'
import { useMirror } from '../../store'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Select, Spinner } from '../ui'

const WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']

export function EventsTab() {
  const [events, setEvents] = useState<CalendarEvent[] | null>(null)
  const [title, setTitle] = useState('')
  const [time, setTime] = useState('09:00')
  const [date, setDate] = useState('')
  const [repeat, setRepeat] = useState<'none' | 'daily' | 'weekly'>('none')
  const [weekday, setWeekday] = useState('monday')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const version = useMirror((s) => s.dataVersion)

  const load = useCallback(async () => {
    try {
      const data = await api.get<unknown>('/api/events')
      setEvents(asList<CalendarEvent>(data, 'events'))
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load events')
      setEvents((e) => e ?? [])
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load, version])

  const add = async (e: FormEvent) => {
    e.preventDefault()
    if (!title.trim() || !time) return
    setBusy(true)
    try {
      const body: Record<string, unknown> = { title: title.trim(), time }
      if (repeat === 'none') {
        if (date) body.date = date
      } else {
        body.repeat = repeat
        if (repeat === 'weekly') body.weekday = weekday
      }
      await api.post('/api/events', body)
      setTitle('')
      setDate('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add event')
    } finally {
      setBusy(false)
    }
  }

  const remove = async (ev: CalendarEvent) => {
    setEvents((list) => list?.filter((x) => x.id !== ev.id) ?? null)
    try {
      await api.del(`/api/events/${ev.id}`)
    } catch {
      await load()
    }
  }

  const describe = (ev: CalendarEvent) => {
    if (ev.when) return ev.when
    const parts = [ev.time]
    if (ev.repeat === 'daily') parts.push('every day')
    else if (ev.repeat === 'weekly') parts.push(`every ${ev.weekday ?? 'week'}`)
    else if (ev.date) parts.push(ev.date)
    return parts.filter(Boolean).join(' · ')
  }

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>New event</SectionTitle>
        <form onSubmit={add} className="flex flex-col gap-2.5">
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" dir="auto" />
          <div className="grid grid-cols-2 gap-2">
            <Input type="time" value={time} onChange={(e) => setTime(e.target.value)} required />
            <Select value={repeat} onChange={(e) => setRepeat(e.target.value as typeof repeat)}>
              <option value="none">One time</option>
              <option value="daily">Every day</option>
              <option value="weekly">Every week</option>
            </Select>
          </div>
          {repeat === 'none' && (
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} placeholder="Date (optional)" />
          )}
          {repeat === 'weekly' && (
            <Select value={weekday} onChange={(e) => setWeekday(e.target.value)}>
              {WEEKDAYS.map((d) => (
                <option key={d} value={d}>
                  {d[0].toUpperCase() + d.slice(1)}
                </option>
              ))}
            </Select>
          )}
          <Button type="submit" variant="primary" loading={busy}>
            <Plus className="h-4 w-4" /> Add event
          </Button>
          <ErrorText>{error}</ErrorText>
        </form>
      </Card>

      <Card>
        <SectionTitle right={events ? <span style={{ color: 'var(--faint)' }}>{events.length}</span> : null}>
          Events
        </SectionTitle>
        {events === null ? (
          <Spinner />
        ) : events.length === 0 ? (
          <Empty>No events yet.</Empty>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {events.map((ev, i) => (
              <li
                key={ev.id ?? i}
                className="flex items-center gap-3 py-3"
                style={{ borderBottom: '1px solid var(--border)' }}
              >
                <div className="flex-1">
                  <div className="text-base" dir="auto">
                    {ev.title}
                  </div>
                  <div className="mt-0.5 flex items-center gap-1.5 text-xs" style={{ color: 'var(--accent)' }}>
                    {ev.repeat && <Repeat className="h-3 w-3" />}
                    {describe(ev)}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void remove(ev)}
                  aria-label="Delete event"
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
