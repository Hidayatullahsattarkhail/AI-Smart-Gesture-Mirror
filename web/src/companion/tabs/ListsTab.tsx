import { useState } from 'react'
import { NotesTab } from './NotesTab'
import { EventsTab } from './EventsTab'

type Segment = 'notes' | 'events'

/** Notes and events share one tab so the bottom bar stays readable on a phone. */
export function ListsTab() {
  const [segment, setSegment] = useState<Segment>('notes')
  return (
    <div className="flex flex-col gap-4">
      <div
        className="grid grid-cols-2 rounded-xl p-1 text-sm"
        style={{ background: 'var(--card)', border: '1px solid var(--border)' }}
        role="tablist"
      >
        {(['notes', 'events'] as Segment[]).map((key) => {
          const on = key === segment
          return (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={on}
              onClick={() => setSegment(key)}
              className="rounded-lg py-2 font-medium capitalize transition"
              style={{
                background: on ? 'var(--card-strong)' : 'transparent',
                color: on ? 'var(--text)' : 'var(--faint)',
                border: `1px solid ${on ? 'var(--border-strong)' : 'transparent'}`,
              }}
            >
              {key}
            </button>
          )
        })}
      </div>
      {segment === 'notes' ? <NotesTab /> : <EventsTab />}
    </div>
  )
}
