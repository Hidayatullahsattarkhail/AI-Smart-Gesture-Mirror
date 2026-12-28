import { AnimatePresence, motion } from 'framer-motion'
import { AlarmClock, Dumbbell, Home, LayoutGrid, ListChecks, Music } from 'lucide-react'
import { useEffect, useState, type ComponentType } from 'react'
import { getToken, setUnauthorizedHandler } from '../lib/api'
import { useMirror } from '../store'
import { PairScreen } from './PairScreen'
import { HomeTab } from './tabs/HomeTab'
import { MusicTab } from './tabs/MusicTab'
import { AlarmsTab } from './tabs/AlarmsTab'
import { ListsTab } from './tabs/ListsTab'
import { FitnessTab } from './tabs/FitnessTab'
import { MirrorTab } from './tabs/MirrorTab'

type TabKey = 'home' | 'music' | 'alarms' | 'lists' | 'fitness' | 'mirror'

// Six tabs keep the labels readable on a 390 px phone: notes + events share "Lists",
// profiles live at the bottom of the Mirror tab.
const TABS: { key: TabKey; label: string; icon: ComponentType<{ className?: string }>; view: ComponentType }[] = [
  { key: 'home', label: 'Home', icon: Home, view: HomeTab },
  { key: 'music', label: 'Music', icon: Music, view: MusicTab },
  { key: 'alarms', label: 'Alarms', icon: AlarmClock, view: AlarmsTab },
  { key: 'lists', label: 'Lists', icon: ListChecks, view: ListsTab },
  { key: 'fitness', label: 'Fitness', icon: Dumbbell, view: FitnessTab },
  { key: 'mirror', label: 'Mirror', icon: LayoutGrid, view: MirrorTab },
]

export function Companion() {
  const [token, setTokenState] = useState<string | null>(() => getToken())
  const [tab, setTab] = useState<TabKey>('home')
  const connect = useMirror((s) => s.connect)
  const connection = useMirror((s) => s.connection)
  const appName = useMirror((s) => s.config?.app_name ?? 'Smart Mirror')
  const ringing = useMirror((s) => s.alarms?.ringing ?? null)
  const workoutActive = useMirror((s) => s.fitness?.active ?? false)

  useEffect(() => {
    setUnauthorizedHandler(() => setTokenState(null))
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!token) return
    connect('companion', token)
    return () => useMirror.getState().disconnect()
  }, [token, connect])

  useEffect(() => {
    document.title = `${appName} · Companion`
  }, [appName])

  if (!token) return <PairScreen onPaired={setTokenState} />

  const active = TABS.find((t) => t.key === tab) ?? TABS[0]
  const View = active.view
  const dot = connection === 'open' ? 'var(--accent)' : connection === 'connecting' ? '#fbbf24' : 'var(--danger)'

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-md flex-col">
      <header
        className="sticky top-0 z-20 flex items-center justify-between px-5 pb-3 pt-[calc(env(safe-area-inset-top)+1rem)]"
        style={{ background: 'linear-gradient(var(--bg) 70%, transparent)' }}
      >
        <div>
          <div className="text-xs uppercase tracking-[0.2em]" style={{ color: 'var(--faint)' }}>
            {appName}
          </div>
          <h1 className="text-xl font-light">{active.label}</h1>
        </div>
        <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--muted)' }}>
          <span className="h-2 w-2 rounded-full" style={{ background: dot, boxShadow: `0 0 8px ${dot}` }} />
          {connection === 'open' ? 'Live' : connection === 'connecting' ? 'Connecting' : 'Offline'}
        </div>
      </header>

      <main className="flex-1 px-5 pb-28">
        <AnimatePresence mode="wait">
          <motion.div
            key={active.key}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.22 }}
          >
            <View />
          </motion.div>
        </AnimatePresence>
      </main>

      <nav
        className="fixed inset-x-0 bottom-0 z-30 mx-auto flex w-full max-w-md justify-around px-1 pb-[calc(env(safe-area-inset-bottom)+0.5rem)] pt-2"
        style={{
          background: 'rgba(5,6,10,0.85)',
          backdropFilter: 'blur(18px)',
          borderTop: '1px solid var(--border)',
        }}
      >
        {TABS.map(({ key, label, icon: Icon }) => {
          const on = key === tab
          const badge = (key === 'alarms' && ringing) || (key === 'fitness' && workoutActive)
          return (
            <button
              key={key}
              onClick={() => setTab(key)}
              className="relative flex flex-1 flex-col items-center gap-1 rounded-xl py-1.5 text-[10px] transition"
              style={{ color: on ? 'var(--accent)' : 'var(--faint)' }}
            >
              <Icon className="h-5 w-5" />
              {label}
              {badge && (
                <span
                  className="absolute right-3 top-1 h-2 w-2 rounded-full"
                  style={{ background: 'var(--danger)', boxShadow: '0 0 8px var(--danger)' }}
                />
              )}
            </button>
          )
        })}
      </nav>
    </div>
  )
}
