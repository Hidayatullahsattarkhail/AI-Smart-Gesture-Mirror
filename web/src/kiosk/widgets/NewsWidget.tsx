import { AnimatePresence, motion } from 'framer-motion'
import { useEffect } from 'react'
import { useMirror } from '../../store'
import { Placeholder } from './Placeholder'

const ROTATE_MS = 8000

export function NewsWidget() {
  const news = useMirror((s) => s.news)
  const index = useMirror((s) => s.newsIndex)
  const changedAt = useMirror((s) => s.newsChangedAt)
  const advance = useMirror((s) => s.advanceNews)

  const headlines = news?.headlines ?? []
  const count = headlines.length

  useEffect(() => {
    if (count < 2) return
    const t = window.setInterval(() => advance(1), ROTATE_MS)
    return () => window.clearInterval(t)
  }, [count, changedAt, advance])

  if (!news) return <Placeholder label="News" text="Waiting for headlines…" />
  if (news.error || !count) return <Placeholder label="News" text={news.error || 'Add your NewsAPI key in config.json'} />

  const i = ((index % count) + count) % count
  const item = headlines[i]
  const dots = Math.min(count, 8)
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between">
        <span className="widget-label">News</span>
        <span style={{ fontSize: '8cqh', color: 'var(--faint)' }}>{item.source}</span>
      </div>
      <div className="relative flex flex-1 items-center" style={{ minHeight: 0 }}>
        <AnimatePresence mode="wait">
          <motion.p
            key={`${i}-${item.title}`}
            style={{
              margin: 0,
              fontSize: '19cqh',
              lineHeight: 1.3,
              fontWeight: 300,
              display: '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
            }}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.45 }}
          >
            {item.title}
          </motion.p>
        </AnimatePresence>
      </div>
      <div className="flex items-center" style={{ gap: '1.4cqw' }}>
        {Array.from({ length: dots }).map((_, d) => (
          <span
            key={d}
            className="rounded-full"
            style={{
              width: d === i % dots ? '4cqw' : '1.4cqw',
              height: '3.5cqh',
              background: d === i % dots ? 'var(--accent)' : 'var(--border-strong)',
              transition: 'all 300ms ease',
            }}
          />
        ))}
        <span style={{ marginLeft: 'auto', fontSize: '8cqh', color: 'var(--faint)' }}>
          {i + 1} / {count}
        </span>
      </div>
    </div>
  )
}
