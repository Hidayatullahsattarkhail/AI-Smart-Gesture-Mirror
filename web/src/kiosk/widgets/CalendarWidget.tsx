import { AnimatePresence, motion } from 'framer-motion'
import { useMirror } from '../../store'
import { Placeholder } from './Placeholder'

const MAX_ROWS = 5

export function CalendarWidget() {
  const calendar = useMirror((s) => s.calendar)
  const events = calendar?.events ?? []
  if (!calendar) return <Placeholder label="Upcoming" text="Waiting for calendar…" />
  if (!events.length) return <Placeholder label="Upcoming" text="No upcoming events. Add some from your phone." />
  const shown = events.slice(0, MAX_ROWS)
  return (
    <div className="flex h-full flex-col">
      <span className="widget-label">Upcoming</span>
      <ul className="m-0 flex flex-1 list-none flex-col p-0" style={{ gap: '3.5cqh', marginTop: '5cqh' }}>
        <AnimatePresence initial={false}>
          {shown.map((e, idx) => (
            <motion.li
              key={e.id ?? `${e.title}-${idx}`}
              className="flex items-baseline"
              style={{ gap: '4cqw' }}
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 8 }}
              transition={{ duration: 0.3, delay: idx * 0.04 }}
            >
              <span
                style={{
                  minWidth: '22cqw',
                  fontSize: '9.5cqh',
                  color: 'var(--accent)',
                  fontWeight: 500,
                  letterSpacing: '0.03em',
                  fontVariantNumeric: 'tabular-nums',
                }}
              >
                {e.when || e.time}
              </span>
              <span
                style={{
                  fontSize: '10.5cqh',
                  lineHeight: 1.3,
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {e.title}
              </span>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
      {events.length > MAX_ROWS && (
        <span style={{ fontSize: '8cqh', color: 'var(--faint)' }}>+{events.length - MAX_ROWS} more</span>
      )}
    </div>
  )
}
