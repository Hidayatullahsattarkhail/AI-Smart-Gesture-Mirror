import { AnimatePresence, motion } from 'framer-motion'
import { Check } from 'lucide-react'
import { useMirror } from '../../store'
import { Placeholder } from './Placeholder'

const MAX_ROWS = 6

export function NotesWidget() {
  const notes = useMirror((s) => s.notes)
  const persona = useMirror((s) => s.config?.persona_name ?? 'Mirror')
  const list = notes?.notes ?? []
  if (!notes) return <Placeholder label="Notes" text="Waiting for notes…" />
  if (!list.length) return <Placeholder label="Notes" text={`Say “Hey ${persona}, add a note…” or use your phone.`} />
  const shown = list.slice(0, MAX_ROWS)
  return (
    <div className="flex h-full flex-col">
      <span className="widget-label">Notes</span>
      <ul className="m-0 flex flex-1 list-none flex-col p-0" style={{ gap: '3cqh', marginTop: '5cqh' }}>
        <AnimatePresence initial={false}>
          {shown.map((n, idx) => (
            <motion.li
              key={n.id}
              className="flex items-center"
              style={{ gap: '3cqw', color: n.done ? 'var(--faint)' : 'var(--text)' }}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, height: 0 }}
              transition={{ duration: 0.3, delay: idx * 0.03 }}
            >
              <span
                className="flex shrink-0 items-center justify-center rounded-full"
                style={{
                  width: '8cqh',
                  height: '8cqh',
                  border: `1px solid ${n.done ? 'var(--border)' : 'var(--accent)'}`,
                  background: n.done ? 'var(--border)' : 'transparent',
                }}
              >
                {n.done && <Check style={{ width: '5cqh', height: '5cqh' }} />}
              </span>
              <span
                style={{
                  fontSize: '10.5cqh',
                  lineHeight: 1.3,
                  textDecoration: n.done ? 'line-through' : 'none',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {n.text}
              </span>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
      {list.length > MAX_ROWS && (
        <span style={{ fontSize: '8cqh', color: 'var(--faint)' }}>+{list.length - MAX_ROWS} more</span>
      )}
    </div>
  )
}
