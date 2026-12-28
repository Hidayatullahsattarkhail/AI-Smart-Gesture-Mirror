import { AnimatePresence, motion } from 'framer-motion'
import { Mic, Sparkles, Volume2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useMirror } from '../store'
import { isUrdu } from '../lib/utils'

const REPLY_LINGER_MS = 8000

function Waveform({ tone }: { tone: 'listening' | 'speaking' }) {
  return (
    <span className="flex items-end gap-[0.3vh]" style={{ height: '2.2vh' }}>
      {[0, 1, 2, 3, 4].map((i) => (
        <motion.span
          key={i}
          className="block rounded-full"
          style={{
            width: '0.45vh',
            height: '100%',
            background: tone === 'listening' ? 'var(--accent)' : 'var(--accent-2)',
            transformOrigin: 'bottom',
          }}
          animate={{ scaleY: [0.3, 1, 0.45, 0.85, 0.3] }}
          transition={{ duration: 0.95, repeat: Infinity, ease: 'easeInOut', delay: i * 0.09 }}
        />
      ))}
    </span>
  )
}

function Dots() {
  return (
    <span className="flex items-center gap-[0.5vh]">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="block rounded-full"
          style={{
            width: '0.8vh',
            height: '0.8vh',
            background: 'var(--accent)',
            animation: `pulse-dot 1.1s ease-in-out ${i * 0.18}s infinite`,
          }}
        />
      ))}
    </span>
  )
}

export function AssistantOverlay() {
  const voice = useMirror((s) => s.voice)
  const transcript = useMirror((s) => s.transcript)
  const reply = useMirror((s) => s.reply)
  const partial = useMirror((s) => s.partial)
  const persona = useMirror((s) => s.config?.persona_name ?? 'Mirror')
  const [, tick] = useState(0)

  // Re-evaluate visibility when the reply linger window expires.
  useEffect(() => {
    if (!reply) return
    const remaining = reply.at + REPLY_LINGER_MS - Date.now()
    const t = window.setTimeout(() => tick((n) => n + 1), Math.max(0, remaining) + 20)
    return () => window.clearTimeout(t)
  }, [reply])

  const busy = voice.state !== 'idle' && voice.state !== 'disabled'
  const replyFresh = !!reply && Date.now() - reply.at < REPLY_LINGER_MS
  const visible = busy || replyFresh

  const stateLabel: Record<string, string> = {
    listening: 'Listening',
    thinking: 'Thinking',
    speaking: 'Speaking',
    idle: persona,
    disabled: 'Voice off',
  }
  const langTag = (voice.lang || reply?.lang || transcript?.lang || '').toUpperCase()
  const replyText = reply?.display || reply?.text || ''
  const replyIsUrdu = reply?.lang === 'ur' || isUrdu(replyText)
  const transcriptIsUrdu = transcript?.lang === 'ur' || isUrdu(transcript?.text)
  // While the model is still generating, show the text as it forms (muted); the reply replaces it.
  const showPartial =
    !!partial && (voice.state === 'thinking' || voice.state === 'speaking') && (!reply || reply.at < partial.at)
  const partialIsUrdu = isUrdu(partial?.text)

  return (
    <div className="pointer-events-none fixed inset-x-0 z-[600] flex justify-center" style={{ bottom: '5vh' }}>
      <AnimatePresence>
        {visible && (
          <motion.div
            key="overlay"
            className="flex flex-col items-center text-center"
            style={{ width: '44vw', gap: '1.4vh' }}
            initial={{ opacity: 0, y: 24, filter: 'blur(8px)' }}
            animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, y: 16, filter: 'blur(8px)' }}
            transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
          >
            <motion.div
              layout
              className="glass glass-strong flex items-center"
              style={{
                padding: '0.9vh 1.8vh',
                gap: '1.2vh',
                borderRadius: '999px',
                fontSize: 'max(11px, 1.5vh)',
                letterSpacing: '0.12em',
                textTransform: 'uppercase',
                color: 'var(--muted)',
                fontWeight: 500,
              }}
            >
              {voice.state === 'listening' && <Waveform tone="listening" />}
              {voice.state === 'speaking' && <Waveform tone="speaking" />}
              {voice.state === 'thinking' && <Dots />}
              {(voice.state === 'idle' || voice.state === 'disabled') && (
                <Sparkles style={{ width: '1.8vh', height: '1.8vh', color: 'var(--accent)' }} />
              )}
              <span>{stateLabel[voice.state] ?? persona}</span>
              {voice.state === 'listening' && <Mic style={{ width: '1.6vh', height: '1.6vh' }} />}
              {voice.state === 'speaking' && <Volume2 style={{ width: '1.6vh', height: '1.6vh' }} />}
              {langTag && (
                <span
                  className="rounded-full"
                  style={{ padding: '0.1vh 0.9vh', border: '1px solid var(--border-strong)', fontSize: '0.8em' }}
                >
                  {langTag === 'UR' ? 'اردو' : langTag}
                </span>
              )}
            </motion.div>

            <AnimatePresence mode="wait">
              {transcript?.text && (
                <motion.p
                  key={transcript.text}
                  dir="auto"
                  className={transcriptIsUrdu ? 'urdu' : ''}
                  style={{
                    margin: 0,
                    fontStyle: transcriptIsUrdu ? 'normal' : 'italic',
                    color: 'var(--muted)',
                    fontSize: 'max(14px, 2vh)',
                    textShadow: '0 2px 12px rgba(0,0,0,0.6)',
                  }}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.3 }}
                >
                  “{transcript.text}”
                </motion.p>
              )}
            </AnimatePresence>

            <AnimatePresence mode="wait">
              {showPartial && partial ? (
                <motion.p
                  key="partial"
                  data-testid="partial"
                  dir="auto"
                  className={partialIsUrdu ? 'urdu' : ''}
                  style={{
                    margin: 0,
                    fontSize: 'clamp(1.2rem, 2.6vh, 2.6rem)',
                    fontWeight: 300,
                    lineHeight: partialIsUrdu ? 1.9 : 1.3,
                    color: 'var(--muted)',
                    textShadow: '0 2px 24px rgba(0,0,0,0.7)',
                  }}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.3 }}
                >
                  {partial.text}
                  <span style={{ opacity: 0.6 }}>▍</span>
                </motion.p>
              ) : replyFresh && replyText ? (
                <motion.p
                  key={replyText}
                  dir="auto"
                  className={replyIsUrdu ? 'urdu' : ''}
                  style={{
                    margin: 0,
                    fontSize: 'clamp(1.4rem, 3vh, 3rem)',
                    fontWeight: 300,
                    lineHeight: replyIsUrdu ? 1.9 : 1.3,
                    textShadow: '0 2px 24px rgba(0,0,0,0.7), 0 0 40px var(--glow)',
                  }}
                  initial={{ opacity: 0, y: 12, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: -10 }}
                  transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
                >
                  {replyText}
                </motion.p>
              ) : null}
            </AnimatePresence>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
