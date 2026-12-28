import { Dumbbell, Play, Square } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../../lib/api'
import type { ExerciseInfo, FitnessState, Workout } from '../../lib/types'
import { formatCountdown } from '../../lib/utils'
import { useMirror } from '../../store'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Spinner } from '../ui'

function describeWorkout(w: Workout): string {
  const dur = w.notes && /^\d+s$/.test(w.notes) ? formatCountdown(Number(w.notes.slice(0, -1))) : ''
  const amount = w.exercise === 'plank' ? `${w.reps} s` : `${w.reps} reps`
  return dur ? `${amount} · ${dur}` : amount
}

export function FitnessTab() {
  const live = useMirror((s) => s.fitness)
  const liveAt = useMirror((s) => s.fitnessAt)
  const language = useMirror((s) => s.settings.language)
  const [state, setState] = useState<FitnessState | null>(null)
  const [exercise, setExercise] = useState('squat')
  const [target, setTarget] = useState('')
  const [history, setHistory] = useState<Workout[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [lastSummary, setLastSummary] = useState('')
  const [, tick] = useState(0)

  const loadState = useCallback(async () => {
    try {
      setState(await api.get<FitnessState>('/api/fitness'))
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Fitness coach unavailable')
    }
  }, [])
  const loadHistory = useCallback(async () => {
    try {
      const data = await api.get<unknown>('/api/fitness/history')
      setHistory(Array.isArray(data) ? (data as Workout[]) : [])
    } catch {
      setHistory((h) => h ?? [])
    }
  }, [])

  useEffect(() => {
    void loadState()
    void loadHistory()
  }, [loadState, loadHistory])

  // Prefer the live socket payload once it arrives; refresh history when a workout ends.
  const wasActive = state?.active ?? false
  useEffect(() => {
    if (!live) return
    setState(live)
    if (wasActive && !live.active) void loadHistory()
  }, [live, loadHistory]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!state?.active) return
    const t = window.setInterval(() => tick((n) => n + 1), 1000)
    return () => window.clearInterval(t)
  }, [state?.active])

  const exercises: ExerciseInfo[] = state?.exercises?.length
    ? state.exercises
    : [
        { key: 'squat', name: 'squats', kind: 'reps' },
        { key: 'pushup', name: 'push-ups', kind: 'reps' },
        { key: 'bicep_curl', name: 'bicep curls', kind: 'reps' },
        { key: 'plank', name: 'plank', kind: 'hold' },
      ]
  const selected = exercises.find((e) => e.key === exercise) ?? exercises[0]
  const isHold = selected?.kind === 'hold'

  const start = async () => {
    setBusy(true)
    setError('')
    setLastSummary('')
    try {
      const body: Record<string, unknown> = { exercise: selected.key }
      if (!isHold && target.trim()) body.target = Number(target)
      if (language && language !== 'auto') body.lang = language
      setState(await api.post<FitnessState>('/api/fitness/start', body))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not start')
    } finally {
      setBusy(false)
    }
  }
  const stop = async () => {
    setBusy(true)
    try {
      const r = await api.post<{ summary?: string; active?: boolean }>('/api/fitness/stop')
      if (r?.summary) setLastSummary(r.summary)
      await loadState()
      await loadHistory()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not stop')
    } finally {
      setBusy(false)
    }
  }

  const active = state?.active ?? false
  const elapsed = state?.active ? Math.floor(state.elapsed + (liveAt ? (Date.now() - liveAt) / 1000 : 0)) : state?.elapsed ?? 0
  const counter = state?.kind === 'hold' ? formatCountdown(state.hold_seconds) : String(state?.reps ?? 0)
  const feedback = (language === 'ur' ? state?.feedback_ur : state?.feedback) || state?.feedback || ''

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle right={active ? <span style={{ color: 'var(--accent)' }}>Live</span> : null}>
          {active ? 'Workout in progress' : 'Start a workout'}
        </SectionTitle>
        {active && state ? (
          <div data-testid="fitness-live" className="flex flex-col items-center py-2 text-center">
            <div className="text-xs uppercase tracking-[0.25em]" style={{ color: 'var(--faint)' }}>
              {state.exercise_name}
              {state.target ? ` · target ${state.target}` : ''}
            </div>
            <div className="mt-1 text-6xl font-extralight tabular-nums" data-testid="fitness-live-count">
              {counter}
            </div>
            <div className="mt-2 flex items-center gap-3 text-xs" style={{ color: 'var(--muted)' }}>
              <span className="rounded-full px-2 py-0.5 uppercase tracking-widest" style={{ border: '1px solid var(--border-strong)' }}>
                {state.stage}
              </span>
              <span className="tabular-nums">{formatCountdown(elapsed)}</span>
            </div>
            {feedback && (
              <p className="mt-3 text-sm" dir="auto" style={{ color: 'var(--accent)' }}>
                {feedback}
              </p>
            )}
            <Button variant="danger" onClick={() => void stop()} loading={busy} className="mt-4">
              <Square className="h-4 w-4" /> Stop workout
            </Button>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap gap-2">
              {exercises.map((e) => {
                const on = e.key === selected?.key
                return (
                  <button
                    key={e.key}
                    type="button"
                    onClick={() => setExercise(e.key)}
                    className="rounded-full px-3 py-1.5 text-sm capitalize"
                    style={{
                      border: `1px solid ${on ? 'var(--accent)' : 'var(--border-strong)'}`,
                      background: on ? 'var(--card-strong)' : 'var(--card)',
                      color: on ? 'var(--text)' : 'var(--muted)',
                    }}
                  >
                    {e.name}
                  </button>
                )
              })}
            </div>
            <div className="mt-3 flex gap-2">
              {!isHold && (
                <Input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={500}
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                  placeholder="Target reps (optional)"
                  aria-label="Target reps"
                />
              )}
              <Button variant="primary" onClick={() => void start()} loading={busy} className="shrink-0">
                <Play className="h-4 w-4" /> Start
              </Button>
            </div>
            <p className="mt-3 text-xs" style={{ color: 'var(--faint)' }}>
              Or just say “Hey Mirror, let’s do 10 squats”. The mirror counts out loud and corrects your form.
              <span className="urdu block" dir="rtl">
                یا کہیں «ہے مرر، اسکواٹس شروع کرو»
              </span>
            </p>
          </>
        )}
        {lastSummary && (
          <p className="mt-3 text-sm" dir="auto" style={{ color: 'var(--accent)' }}>
            {lastSummary}
          </p>
        )}
        <ErrorText>{error}</ErrorText>
      </Card>

      {state?.posture && !active && (
        <Card>
          <SectionTitle right={<span style={{ color: state.posture.score < 60 ? 'var(--danger)' : 'var(--accent)' }}>{state.posture.score}</span>}>
            Posture
          </SectionTitle>
          <p className="text-sm" style={{ color: 'var(--muted)' }}>
            {state.posture.tips?.length ? state.posture.tips.join(' ') : 'Looking good. Keep it up.'}
          </p>
        </Card>
      )}

      <Card>
        <SectionTitle right={history ? <span style={{ color: 'var(--faint)' }}>{history.length}</span> : null}>
          History
        </SectionTitle>
        {history === null ? (
          <Spinner />
        ) : history.length === 0 ? (
          <Empty>No workouts yet.</Empty>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0" data-testid="fitness-history">
            {history.map((w) => (
              <li key={w.id} className="flex items-center gap-3 py-3" style={{ borderBottom: '1px solid var(--border)' }}>
                <div
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full"
                  style={{ background: 'var(--card-strong)', border: '1px solid var(--border)', color: 'var(--accent)' }}
                >
                  <Dumbbell className="h-4 w-4" />
                </div>
                <div className="flex-1">
                  <div className="text-base capitalize">{w.exercise.replace('_', ' ')}</div>
                  <div className="text-xs" style={{ color: 'var(--faint)' }}>
                    {new Date(w.started_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}
                  </div>
                </div>
                <div className="text-sm" style={{ color: 'var(--muted)' }}>
                  {describeWorkout(w)}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
