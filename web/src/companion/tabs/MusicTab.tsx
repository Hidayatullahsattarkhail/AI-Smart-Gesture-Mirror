import { ExternalLink, Music2, Pause, Play, RefreshCw, Search, SkipBack, SkipForward, Volume2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '../../lib/api'
import type { LibraryTrack, PlayResult, SpotifyAuth } from '../../lib/types'
import { formatCountdown } from '../../lib/utils'
import { useMirror } from '../../store'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Spinner } from '../ui'

type Source = 'auto' | 'local' | 'spotify'

const REASONS: Record<string, string> = {
  no_music: "No songs found. Put music files in the mirror's music/ folder or connect Spotify.",
  not_found: "Couldn't find that. Try an artist, song or folder name.",
  no_device: 'Open Spotify on your phone or computer first, then try again.',
  premium: 'Spotify playback needs a Premium account.',
  not_connected: 'Connect Spotify below first, or add songs to the music folder.',
  error: "The mirror couldn't play that. Please try again.",
  end_of_queue: 'That was the last song.',
  start_of_queue: 'This is the first song.',
}

function describe(result: PlayResult): string {
  if (result.ok) {
    const t = result.track
    return t ? `Playing ${t.title}${t.artist ? ` — ${t.artist}` : ''}` : 'Playing'
  }
  return REASONS[result.reason ?? 'error'] ?? REASONS.error
}

export function MusicTab() {
  const music = useMirror((s) => s.music)
  const receivedAt = useMirror((s) => s.musicAt)
  const [source, setSource] = useState<Source>('auto')
  const [query, setQuery] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [library, setLibrary] = useState<LibraryTrack[] | null>(null)
  const [spotify, setSpotify] = useState<SpotifyAuth | null>(null)
  const [code, setCode] = useState('')
  const [volume, setVolume] = useState<number>(music?.volume ?? 60)
  const volumeTimer = useRef<number | null>(null)
  const [, tick] = useState(0)

  const playing = music?.state === 'playing'
  useEffect(() => {
    if (!playing) return
    const t = window.setInterval(() => tick((n) => n + 1), 1000)
    return () => window.clearInterval(t)
  }, [playing])

  useEffect(() => {
    if (music?.volume != null) setVolume(music.volume)
  }, [music?.volume])

  const loadLibrary = useCallback(async () => {
    try {
      const data = await api.get<LibraryTrack[]>('/api/music/library')
      setLibrary(Array.isArray(data) ? data : [])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load library')
      setLibrary((l) => l ?? [])
    }
  }, [])

  const loadSpotify = useCallback(async () => {
    try {
      setSpotify(await api.get<SpotifyAuth>('/api/music/spotify/auth'))
    } catch {
      setSpotify(null)
    }
  }, [])

  useEffect(() => {
    void loadLibrary()
    void loadSpotify()
  }, [loadLibrary, loadSpotify])

  const run = async (fn: () => Promise<PlayResult>) => {
    setBusy(true)
    setError('')
    try {
      const result = await fn()
      setMessage(describe(result))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
    } finally {
      setBusy(false)
    }
  }

  const play = (q?: string, src?: Source) =>
    run(() =>
      api.post<PlayResult>('/api/music/play', {
        query: q?.trim() || undefined,
        source: (src ?? source) === 'auto' ? undefined : (src ?? source),
      }),
    )
  const action = (name: 'pause' | 'resume' | 'next' | 'previous' | 'stop') =>
    run(() => api.post<PlayResult>(`/api/music/${name}`))

  const submit = (e: FormEvent) => {
    e.preventDefault()
    void play(query)
  }

  const onVolume = (v: number) => {
    setVolume(v)
    if (volumeTimer.current) window.clearTimeout(volumeTimer.current)
    volumeTimer.current = window.setTimeout(() => {
      api.put('/api/music/volume', { volume: v }).catch(() => undefined)
    }, 300)
  }

  const connectSpotify = async () => {
    if (!code.trim()) return
    setBusy(true)
    setError('')
    try {
      const r = await api.post<{ connected: boolean }>('/api/music/spotify/code', { code: code.trim() })
      setCode('')
      setMessage(r.connected ? 'Spotify connected.' : 'Spotify did not accept the code.')
      await loadSpotify()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not connect Spotify')
    } finally {
      setBusy(false)
    }
  }

  const disconnectSpotify = async () => {
    try {
      await api.del('/api/music/spotify')
      await loadSpotify()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not disconnect')
    }
  }

  const elapsed = playing ? (music?.position ?? 0) + (Date.now() - receivedAt) / 1000 : (music?.position ?? 0)
  const duration = music?.duration ?? null
  const pct = duration ? Math.min(100, (elapsed / duration) * 100) : 0
  const hasTrack = !!music && music.state !== 'stopped' && !!music.title

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle
          right={
            <span className="text-xs uppercase tracking-wider" style={{ color: 'var(--accent)' }}>
              {music?.source === 'spotify' ? 'Spotify' : 'Library'}
            </span>
          }
        >
          Now playing
        </SectionTitle>
        <div className="flex items-center gap-3">
          <div
            className="flex h-16 w-16 flex-shrink-0 items-center justify-center overflow-hidden rounded-xl"
            style={{ background: 'var(--card-strong)', border: '1px solid var(--border)' }}
          >
            {music?.art_url ? (
              <img src={music.art_url} alt="" className="h-full w-full object-cover" />
            ) : (
              <Music2 className="h-7 w-7" style={{ color: hasTrack ? 'var(--accent)' : 'var(--faint)' }} />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-base" dir="auto">
              {hasTrack ? music?.title : 'Nothing playing'}
            </div>
            <div className="truncate text-sm" style={{ color: 'var(--muted)' }} dir="auto">
              {hasTrack ? music?.artist || music?.album || '' : 'Say “Hey Mirror, play some music”'}
            </div>
            {hasTrack && (
              <div className="mt-2 flex items-center gap-2 text-[11px]" style={{ color: 'var(--faint)' }}>
                <span className="tabular-nums">{formatCountdown(elapsed)}</span>
                <div className="h-1 flex-1 overflow-hidden rounded-full" style={{ background: 'var(--border)' }}>
                  <div className="h-full accent-bg" style={{ width: `${pct}%`, transition: 'width 900ms linear' }} />
                </div>
                <span className="tabular-nums">{duration ? formatCountdown(duration) : '—'}</span>
              </div>
            )}
          </div>
        </div>
        <div className="mt-4 flex items-center justify-center gap-3">
          <Button onClick={() => void action('previous')} aria-label="Previous" className="!px-3">
            <SkipBack className="h-5 w-5" />
          </Button>
          <Button
            variant="primary"
            aria-label={playing ? 'Pause' : 'Play'}
            onClick={() => void (playing ? action('pause') : hasTrack ? action('resume') : play())}
            className="!h-14 !w-14 !rounded-full !px-0"
          >
            {playing ? <Pause className="h-6 w-6" fill="currentColor" /> : <Play className="ml-0.5 h-6 w-6" fill="currentColor" />}
          </Button>
          <Button onClick={() => void action('next')} aria-label="Next" className="!px-3">
            <SkipForward className="h-5 w-5" />
          </Button>
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Volume2 className="h-4 w-4" style={{ color: 'var(--muted)' }} />
          <input
            type="range"
            min={0}
            max={100}
            value={volume}
            onChange={(e) => onVolume(Number(e.target.value))}
            aria-label="Volume"
            className="flex-1"
            style={{ accentColor: 'var(--accent)' }}
          />
          <span className="w-9 text-right text-xs tabular-nums" style={{ color: 'var(--muted)' }}>
            {volume}%
          </span>
        </div>
      </Card>

      <Card>
        <SectionTitle>Play something</SectionTitle>
        <div className="mb-3 grid grid-cols-3 gap-2 text-sm">
          {(['auto', 'local', 'spotify'] as Source[]).map((s) => {
            const on = source === s
            return (
              <button
                key={s}
                type="button"
                onClick={() => setSource(s)}
                className="rounded-xl py-2 capitalize"
                style={{
                  border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                  background: on ? 'var(--card-strong)' : 'transparent',
                }}
              >
                {s === 'local' ? 'Library' : s}
              </button>
            )
          })}
        </div>
        <form onSubmit={submit} className="flex gap-2">
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Artist, song, playlist…"
            dir="auto"
            aria-label="Search music"
          />
          <Button type="submit" variant="primary" loading={busy} aria-label="Play">
            <Search className="h-4 w-4" />
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => void play('')} className="!px-3 !py-1.5 text-xs">
            Play some music
          </Button>
          <Button onClick={() => void action('stop')} className="!px-3 !py-1.5 text-xs">
            Stop
          </Button>
        </div>
        {message && !error && (
          <p className="mt-3 text-sm" style={{ color: 'var(--muted)' }} dir="auto">
            {message}
          </p>
        )}
        <ErrorText>{error}</ErrorText>
      </Card>

      <Card>
        <SectionTitle
          right={
            <button type="button" onClick={() => void loadLibrary()} aria-label="Rescan library" style={{ color: 'var(--faint)' }}>
              <RefreshCw className="h-4 w-4" />
            </button>
          }
        >
          Library{library ? ` · ${library.length}` : ''}
        </SectionTitle>
        {library === null ? (
          <Spinner />
        ) : library.length === 0 ? (
          <Empty>No songs found. Put music files (mp3, flac, wav…) in the mirror's music/ folder.</Empty>
        ) : (
          <ul className="m-0 flex max-h-72 list-none flex-col overflow-auto p-0">
            {library.map((t, i) => (
              <li key={`${t.path ?? t.title}-${i}`} style={{ borderBottom: '1px solid var(--border)' }}>
                <button
                  type="button"
                  onClick={() => void play(t.title, 'local')}
                  className="flex w-full items-center gap-3 py-2.5 text-left"
                >
                  <Play className="h-4 w-4 flex-shrink-0" style={{ color: 'var(--accent)' }} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm" dir="auto">
                      {t.title}
                    </span>
                    <span className="block truncate text-xs" style={{ color: 'var(--faint)' }} dir="auto">
                      {[t.artist, t.folder].filter(Boolean).join(' · ')}
                    </span>
                  </span>
                  {t.duration ? (
                    <span className="text-xs tabular-nums" style={{ color: 'var(--faint)' }}>
                      {formatCountdown(t.duration)}
                    </span>
                  ) : null}
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <SectionTitle
          right={
            spotify ? (
              <span className="text-xs" style={{ color: spotify.connected ? 'var(--accent)' : 'var(--faint)' }}>
                {spotify.connected ? 'Connected' : spotify.configured ? 'Not connected' : 'Not set up'}
              </span>
            ) : null
          }
        >
          Spotify
        </SectionTitle>
        {!spotify ? (
          <Empty>Music is turned off on the mirror.</Empty>
        ) : !spotify.configured ? (
          <div className="text-sm" style={{ color: 'var(--muted)' }}>
            <ol className="m-0 flex list-decimal flex-col gap-1.5 pl-5">
              <li>
                Create an app at{' '}
                <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer" style={{ color: 'var(--accent)' }}>
                  developer.spotify.com
                </a>
                .
              </li>
              <li>
                Add this redirect URI to the app:
                <code className="mt-1 block break-all rounded-lg px-2 py-1 text-xs" style={{ background: 'var(--card-strong)' }}>
                  {spotify.redirect_uri}
                </code>
              </li>
              <li>
                Put the client ID and secret into <code>config.json</code> under <code>music.spotify</code> and restart the mirror.
              </li>
            </ol>
          </div>
        ) : !spotify.connected ? (
          <div className="flex flex-col gap-3">
            {spotify.url && (
              <a
                href={spotify.url}
                target="_blank"
                rel="noreferrer"
                className="accent-bg inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-medium text-black"
              >
                <ExternalLink className="h-4 w-4" /> Connect Spotify
              </a>
            )}
            <p className="text-xs" style={{ color: 'var(--faint)' }}>
              Sign in there. If the page you land on cannot be opened on this phone, copy its address and paste it here:
            </p>
            <div className="flex gap-2">
              <Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Paste the address you were redirected to" />
              <Button onClick={() => void connectSpotify()} loading={busy} disabled={!code.trim()}>
                Connect
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between gap-3 text-sm">
            <span style={{ color: 'var(--muted)' }}>
              {music?.device ? `Playing on ${music.device}` : 'Ready. Open Spotify on a device to play.'}
            </span>
            <Button variant="danger" onClick={() => void disconnectSpotify()} className="!px-3 !py-1.5 text-xs">
              Disconnect
            </Button>
          </div>
        )}
        <p className="mt-3 text-[11px]" style={{ color: 'var(--faint)' }}>
          Spotify playback control requires a Spotify Premium account.
        </p>
      </Card>
    </div>
  )
}
