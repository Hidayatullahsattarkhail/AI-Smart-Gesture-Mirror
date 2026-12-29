import { ArrowLeft, Brain, Check, Dumbbell, Plus, ScanFace, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, api, fetchImageUrl } from '../../lib/api'
import type { EnrolmentStatus, FacesStatus, Fact, UserProfile, VisionState, Workout } from '../../lib/types'
import { formatCountdown } from '../../lib/utils'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Spinner } from '../ui'

const LANGS: { key: string; label: string }[] = [
  { key: 'auto', label: 'Auto' },
  { key: 'en', label: 'English' },
  { key: 'ur', label: 'اردو' },
]
const PREVIEW_MS = 500
const POLL_MS = 500
const SAMPLES = 5

type CameraState = 'loading' | 'live' | 'off' | 'waiting'

/** One person: name, language, face enrolment with live preview, memory and workouts. */
export function ProfileDetail({ userId, onBack }: { userId: number; onBack: () => void }) {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [name, setName] = useState('')
  const [facts, setFacts] = useState<Fact[] | null>(null)
  const [workouts, setWorkouts] = useState<Workout[] | null>(null)
  const [newFact, setNewFact] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // enrolment
  const [camera, setCamera] = useState<CameraState>('loading')
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [enrol, setEnrol] = useState<EnrolmentStatus | null>(null)
  const [enrolError, setEnrolError] = useState('')
  const [faceCount, setFaceCount] = useState(0)
  const [enrolling, setEnrolling] = useState(false)
  const previewRef = useRef<string | null>(null)

  const load = useCallback(async () => {
    try {
      const u = await api.get<UserProfile>(`/api/users/${userId}`)
      setUser(u)
      setName(u.name)
      setFaceCount(u.face_count ?? 0)
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load profile')
    }
    try {
      const f = await api.get<unknown>(`/api/users/${userId}/facts`)
      setFacts(Array.isArray(f) ? (f as Fact[]) : [])
    } catch {
      setFacts((f) => f ?? [])
    }
    try {
      const w = await api.get<unknown>(`/api/users/${userId}/workouts`)
      setWorkouts(Array.isArray(w) ? (w as Workout[]) : [])
    } catch {
      setWorkouts((w) => w ?? [])
    }
  }, [userId])

  useEffect(() => {
    void load()
  }, [load])

  // Live camera preview while this screen is open. The cheap vision/state call gates the
  // snapshot requests so a mirror with its camera off is not polled for images.
  useEffect(() => {
    let stopped = false
    let timer = 0
    let cameraOk: boolean | null = null
    let stateCheckedAt = 0
    const schedule = (ms: number) => {
      timer = window.setTimeout(poll, ms)
    }
    const poll = async () => {
      if (cameraOk !== true || Date.now() - stateCheckedAt > 1500) {
        try {
          const st = await api.get<VisionState>('/api/vision/state')
          cameraOk = !!st.camera
        } catch {
          cameraOk = null // older engine without the endpoint: just try the snapshot
        }
        stateCheckedAt = Date.now()
      }
      if (stopped) return
      if (cameraOk === false) {
        setCamera('off')
        schedule(1000)
        return
      }
      const r = await fetchImageUrl(`/api/vision/snapshot.jpg?t=${Date.now()}`)
      if (stopped) {
        if (r.url) URL.revokeObjectURL(r.url)
        return
      }
      if (r.url) {
        if (previewRef.current) URL.revokeObjectURL(previewRef.current)
        previewRef.current = r.url
        setPreviewUrl(r.url)
        setCamera('live')
      } else if (r.status === 404 || r.status === 409) {
        setCamera('off')
        cameraOk = false
      } else if (r.status === 503) setCamera('waiting')
      else if (r.status !== 401) setCamera((c) => (c === 'live' ? 'waiting' : 'off'))
      schedule(PREVIEW_MS)
    }
    void poll()
    return () => {
      stopped = true
      window.clearTimeout(timer)
      if (previewRef.current) URL.revokeObjectURL(previewRef.current)
      previewRef.current = null
    }
  }, [userId])

  // Poll enrolment progress while it runs.
  useEffect(() => {
    if (!enrolling) return
    let stopped = false
    let timer = 0
    const poll = async () => {
      try {
        const st = await api.get<FacesStatus>(`/api/users/${userId}/faces`)
        if (stopped) return
        setFaceCount(st.face_count)
        const e = st.enrolment
        if (e) setEnrol(e)
        if (!e || e.done) {
          setEnrolling(false)
          if (e?.error) setEnrolError(e.error)
          void load()
          return
        }
      } catch (err) {
        if (stopped) return
        setEnrolError(err instanceof Error ? err.message : 'Lost contact with the mirror')
        setEnrolling(false)
        return
      }
      timer = window.setTimeout(poll, POLL_MS)
    }
    timer = window.setTimeout(poll, POLL_MS)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [enrolling, userId, load])

  const startEnrol = async () => {
    setEnrolError('')
    setEnrol(null)
    try {
      const st = await api.post<EnrolmentStatus>(`/api/users/${userId}/faces`, { samples: SAMPLES })
      setEnrol(st)
      setEnrolling(true)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setEnrolError('Camera is off on the mirror')
      else setEnrolError(err instanceof Error ? err.message : 'Could not start')
    }
  }
  const clearFaces = async () => {
    if (!confirm('Forget this face? The mirror will stop recognising them until you enrol again.')) return
    try {
      await api.del(`/api/users/${userId}/faces`)
      setFaceCount(0)
      setEnrol(null)
      await load()
    } catch (err) {
      setEnrolError(err instanceof Error ? err.message : 'Failed')
    }
  }

  const saveName = async () => {
    if (!name.trim() || name.trim() === user?.name) return
    setBusy(true)
    try {
      setUser(await api.patch<UserProfile>(`/api/users/${userId}`, { name: name.trim() }))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rename')
    } finally {
      setBusy(false)
    }
  }
  const setLang = async (lang: string) => {
    setUser((u) => (u ? { ...u, prefs: { ...(u.prefs ?? {}), lang } } : u))
    try {
      await api.patch(`/api/users/${userId}`, { prefs: { ...(user?.prefs ?? {}), lang } })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save language')
    }
  }
  const addFact = async (e: FormEvent) => {
    e.preventDefault()
    if (!newFact.trim()) return
    setBusy(true)
    try {
      const f = await api.post<Fact>(`/api/users/${userId}/facts`, { fact: newFact.trim() })
      setFacts((list) => [f, ...(list ?? [])])
      setNewFact('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add')
    } finally {
      setBusy(false)
    }
  }
  const removeFact = async (f: Fact) => {
    setFacts((list) => list?.filter((x) => x.id !== f.id) ?? null)
    try {
      await api.del(`/api/users/${userId}/facts/${f.id}`)
    } catch {
      await load()
    }
  }

  const lang = user?.prefs?.lang ?? 'auto'
  const progress = enrol ? Math.min(1, enrol.collected / Math.max(1, enrol.needed)) : 0

  return (
    <div className="flex flex-col gap-5" data-testid="profile-detail">
      <button type="button" onClick={onBack} className="flex items-center gap-2 text-sm" style={{ color: 'var(--muted)' }}>
        <ArrowLeft className="h-4 w-4" /> Profiles
      </button>

      {user === null && !error ? (
        <Spinner />
      ) : (
        <>
          <Card>
            <SectionTitle>Name</SectionTitle>
            <div className="flex gap-2">
              <Input value={name} onChange={(e) => setName(e.target.value)} dir="auto" aria-label="Name" />
              <Button variant="primary" onClick={() => void saveName()} loading={busy} disabled={!name.trim() || name.trim() === user?.name}>
                <Check className="h-4 w-4" />
              </Button>
            </div>
            <div className="mt-4 text-xs uppercase tracking-[0.2em]" style={{ color: 'var(--faint)' }}>
              Reply language
            </div>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {LANGS.map((l) => {
                const on = lang === l.key
                return (
                  <button
                    key={l.key}
                    type="button"
                    onClick={() => void setLang(l.key)}
                    className={`rounded-xl py-2 text-sm ${l.key === 'ur' ? 'urdu' : ''}`}
                    style={{
                      border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                      background: on ? 'var(--card-strong)' : 'transparent',
                    }}
                  >
                    {l.label}
                  </button>
                )
              })}
            </div>
            <ErrorText>{error}</ErrorText>
          </Card>

          <Card>
            <SectionTitle
              right={
                <span className="flex items-center gap-1 text-xs" style={{ color: faceCount ? 'var(--accent)' : 'var(--faint)' }}>
                  <ScanFace className="h-3.5 w-3.5" /> {faceCount ? `${faceCount} samples` : 'Not enrolled'}
                </span>
              }
            >
              Enrol face
            </SectionTitle>
            <div
              className="relative overflow-hidden rounded-xl"
              style={{ aspectRatio: '4 / 3', background: '#000', border: '1px solid var(--border)' }}
              data-testid="camera-preview"
              data-camera={camera}
            >
              {previewUrl && camera === 'live' ? (
                <img src={previewUrl} alt="Mirror camera" className="h-full w-full object-cover" data-testid="snapshot" />
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center gap-1 text-sm" style={{ color: 'var(--faint)' }}>
                  <ScanFace className="h-8 w-8" />
                  {camera === 'off' ? 'Camera is off on the mirror' : camera === 'waiting' ? 'Waiting for the camera…' : 'Connecting to the camera…'}
                </div>
              )}
              {enrolling && (
                <div className="absolute inset-x-0 bottom-0 p-2" style={{ background: 'linear-gradient(transparent, rgba(5,6,10,0.85))' }}>
                  <div className="mb-1 flex justify-between text-xs" style={{ color: 'var(--text)' }}>
                    <span>Collecting samples…</span>
                    <span data-testid="enrol-progress">
                      {enrol?.collected ?? 0} / {enrol?.needed ?? SAMPLES}
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full" style={{ background: 'var(--border-strong)' }}>
                    <div className="h-full rounded-full accent-bg transition-all" style={{ width: `${progress * 100}%` }} />
                  </div>
                </div>
              )}
            </div>
            <p className="mt-3 text-sm" style={{ color: 'var(--muted)' }}>
              Stand in front of the mirror, look at the camera, move your head slightly.
              <span className="urdu block text-sm" dir="rtl">
                آئینے کے سامنے کھڑے ہوں، کیمرے کی طرف دیکھیں، سر کو ہلکا سا گھمائیں۔
              </span>
            </p>
            {enrol?.done && !enrol.error && (
              <p className="mt-2 flex items-center gap-1 text-sm" style={{ color: 'var(--accent)' }} data-testid="enrol-done">
                <Check className="h-4 w-4" /> Face saved · {faceCount} samples. The mirror will greet {user?.name ?? 'them'} by name.
              </p>
            )}
            <ErrorText>{enrolError}</ErrorText>
            <div className="mt-3 flex gap-2">
              <Button variant="primary" onClick={() => void startEnrol()} loading={enrolling} disabled={camera === 'off'} className="flex-1">
                <ScanFace className="h-4 w-4" /> {enrolling ? 'Enrolling…' : faceCount ? 'Add more samples' : 'Start enrolment'}
              </Button>
              {faceCount > 0 && (
                <Button variant="danger" onClick={() => void clearFaces()}>
                  <Trash2 className="h-4 w-4" /> Clear face data
                </Button>
              )}
            </div>
          </Card>

          <Card>
            <SectionTitle right={<Brain className="h-4 w-4" style={{ color: 'var(--faint)' }} />}>What the mirror remembers</SectionTitle>
            <form onSubmit={addFact} className="flex gap-2">
              <Input value={newFact} onChange={(e) => setNewFact(e.target.value)} placeholder="Add something to remember…" dir="auto" />
              <Button type="submit" variant="primary" loading={busy} aria-label="Add fact">
                <Plus className="h-4 w-4" />
              </Button>
            </form>
            {facts === null ? (
              <Spinner />
            ) : facts.length === 0 ? (
              <Empty>Nothing yet. The mirror learns from your conversations.</Empty>
            ) : (
              <ul className="m-0 mt-2 flex list-none flex-col p-0" data-testid="facts">
                {facts.map((f) => (
                  <li key={f.id} className="flex items-start gap-3 py-2.5" style={{ borderBottom: '1px solid var(--border)' }}>
                    <span className="flex-1 text-sm" dir="auto">
                      {f.fact}
                    </span>
                    <button type="button" onClick={() => void removeFact(f)} aria-label="Forget" className="p-1" style={{ color: 'var(--faint)' }}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <SectionTitle right={<Dumbbell className="h-4 w-4" style={{ color: 'var(--faint)' }} />}>Workouts</SectionTitle>
            {workouts === null ? (
              <Spinner />
            ) : workouts.length === 0 ? (
              <Empty>No workouts yet. Say “Hey Mirror, let’s do 10 squats”.</Empty>
            ) : (
              <ul className="m-0 flex list-none flex-col p-0">
                {workouts.map((w) => {
                  const secs = w.notes && /^\d+s$/.test(w.notes) ? Number(w.notes.slice(0, -1)) : null
                  return (
                    <li key={w.id} className="flex items-center gap-3 py-2.5" style={{ borderBottom: '1px solid var(--border)' }}>
                      <div className="flex-1">
                        <div className="text-sm capitalize">{w.exercise.replace('_', ' ')}</div>
                        <div className="text-xs" style={{ color: 'var(--faint)' }}>
                          {new Date(w.started_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}
                        </div>
                      </div>
                      <div className="text-sm" style={{ color: 'var(--muted)' }}>
                        {w.exercise === 'plank' ? `${w.reps} s` : `${w.reps} reps`}
                        {secs !== null ? ` · ${formatCountdown(secs)}` : ''}
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  )
}
