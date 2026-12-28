import { AnimatePresence } from 'framer-motion'
import { useEffect, type ComponentType } from 'react'
import { useMirror } from '../store'
import { WIDGET_NAMES } from '../lib/types'
import { AuroraBackground } from './AuroraBackground'
import { WidgetFrame } from './WidgetFrame'
import { GestureController } from './GestureController'
import { VirtualCursor } from './VirtualCursor'
import { AssistantOverlay } from './AssistantOverlay'
import { GreetingBanner } from './GreetingBanner'
import { PairingCard } from './PairingCard'
import { RingingOverlay } from './RingingOverlay'
import { Toasts } from './Toasts'
import { StatusChip } from './StatusChip'
import { PostureChip } from './PostureChip'
import { PresenceDimmer } from './PresenceDimmer'
import { FitnessOverlay } from './FitnessOverlay'
import { ClockWidget } from './widgets/ClockWidget'
import { WeatherWidget } from './widgets/WeatherWidget'
import { NewsWidget } from './widgets/NewsWidget'
import { CalendarWidget } from './widgets/CalendarWidget'
import { NotesWidget } from './widgets/NotesWidget'
import { MotivationWidget } from './widgets/MotivationWidget'
import { MusicWidget } from './widgets/MusicWidget'
import { AlarmsWidget } from './widgets/AlarmsWidget'

const WIDGETS: Record<string, ComponentType> = {
  clock: ClockWidget,
  weather: WeatherWidget,
  news: NewsWidget,
  calendar: CalendarWidget,
  notes: NotesWidget,
  motivation: MotivationWidget,
  music: MusicWidget,
  alarms: AlarmsWidget,
}

export function Kiosk() {
  const connect = useMirror((s) => s.connect)
  const layout = useMirror((s) => s.layout)
  const config = useMirror((s) => s.config)
  const workoutActive = useMirror((s) => !!(s.fitness?.active || s.fitnessOverlayForced))
  const kiosk = new URLSearchParams(location.search).get('kiosk') === '1'

  useEffect(() => {
    connect('kiosk')
    return () => useMirror.getState().disconnect()
  }, [connect])

  useEffect(() => {
    document.body.classList.toggle('kiosk', kiosk)
  }, [kiosk])

  const features = config?.features
  const enabled = (config?.ui.widgets?.length ? config.ui.widgets : WIDGET_NAMES).filter((n) => WIDGETS[n])
  const visibleWidgets = enabled.filter((name) => {
    if (layout[name]?.visible === false) return false
    if (name === 'motivation' && config?.ui.show_motivation === false) return false
    if (name === 'motivation' && workoutActive) return false // the rep counter uses that spot
    if (name === 'music' && features && features.music === false) return false
    if (name === 'alarms' && features && features.alarms === false) return false
    return true
  })

  return (
    <div className={`relative h-full w-full overflow-hidden ${kiosk ? 'kiosk' : ''}`}>
      <AuroraBackground />
      <StatusChip />
      <PostureChip />
      <GreetingBanner />
      <div className="absolute inset-0">
        <AnimatePresence>
          {visibleWidgets.map((name) => {
            const Widget = WIDGETS[name]
            return (
              <WidgetFrame key={name} name={name} rect={layout[name]} plain={name === 'motivation'}>
                <Widget />
              </WidgetFrame>
            )
          })}
        </AnimatePresence>
      </div>
      <AssistantOverlay />
      <FitnessOverlay />
      <PairingCard />
      <PresenceDimmer />
      <RingingOverlay />
      <Toasts />
      <VirtualCursor />
      <GestureController />
    </div>
  )
}
