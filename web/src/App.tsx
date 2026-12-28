import { useEffect } from 'react'
import { Kiosk } from './kiosk/Kiosk'
import { Companion } from './companion/Companion'
import { selectTheme, useMirror } from './store'

function useTheme() {
  const theme = useMirror(selectTheme)
  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
}

export default function App() {
  useTheme()
  const isCompanion = location.pathname === '/app' || location.pathname.startsWith('/app/')
  useEffect(() => {
    document.body.classList.toggle('companion', isCompanion)
  }, [isCompanion])
  return isCompanion ? <Companion /> : <Kiosk />
}
