import { BotOff, CameraOff, MicOff, WifiOff } from 'lucide-react'
import { useMirror } from '../store'

/** Tiny corner indicator, only rendered when something is off. */
export function StatusChip() {
  const status = useMirror((s) => s.systemStatus)
  const connection = useMirror((s) => s.connection)
  const items: { key: string; icon: typeof CameraOff; label: string }[] = []
  if (connection !== 'open') items.push({ key: 'ws', icon: WifiOff, label: 'Reconnecting to engine' })
  if (status && status.camera === false) items.push({ key: 'cam', icon: CameraOff, label: 'Camera off' })
  if (status && status.mic === false) items.push({ key: 'mic', icon: MicOff, label: 'Microphone off' })
  if (status && status.ai === false) items.push({ key: 'ai', icon: BotOff, label: 'AI not configured' })
  if (!items.length) return null
  return (
    <div
      className="pointer-events-none fixed z-[500] flex items-center"
      style={{ left: '2vh', top: '2vh', gap: '1.2vh', color: 'var(--faint)' }}
    >
      {items.map(({ key, icon: Icon, label }) => (
        <span key={key} title={label} className="flex items-center" style={{ gap: '0.5vh' }}>
          <Icon style={{ width: '1.8vh', height: '1.8vh' }} />
          <span style={{ fontSize: 'max(9px, 1.2vh)', letterSpacing: '0.08em' }}>{label}</span>
        </span>
      ))}
    </div>
  )
}
