import { useEffect, useRef } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { read } from './health'

type Attempt = {
  model_version: string
  status: 'ready' | 'insufficient'
  cutoff_at: string
  reason: string | null
  horizons: number
}

type ForecastStatus = {
  revision: number
  zone: string
  local_date: string
  daily_at: string
  attempts: Attempt[]
}

const names: Record<string, string> = {
  'moving-average-v1': '7-day mean',
  'simple-exponential-smoothing-v1': 'Exponential smoothing',
  'ols-v1': 'OLS',
  'ridge-v1': 'Ridge',
}

// Watch only while Personal is signed in. A committed edit in another tab or
// device invalidates the active views without replacing a meal draft.
export function ForecastSchedule({ visible }: { visible: boolean }) {
  const cache = useQueryClient()
  const previous = useRef<string | undefined>(undefined)
  const status = useQuery({
    queryKey: ['forecast-status', 'personal'],
    queryFn: ({ signal }) => read<ForecastStatus>('analytics/forecast-status', 'personal', signal),
    refetchInterval: 30000,
    refetchOnWindowFocus: true,
  })
  const data = status.data
  const token = data && [data.revision, data.zone, data.local_date].join('/')
  useEffect(() => {
    if (!token) return
    if (previous.current && previous.current !== token) {
      void cache.invalidateQueries({
        predicate: ({ queryKey }) => queryKey[1] === 'personal' && queryKey[0] !== 'forecast-status',
      })
    }
    previous.current = token
  }, [cache, token])

  if (!visible) return null
  if (status.isError) return <p role="status">Daily schedule unavailable. <button onClick={() => status.refetch()}>Retry</button></p>
  if (!data) return null
  const ready = data.attempts.filter(a => a.status === 'ready').length
  const clock = new Intl.DateTimeFormat('en-GB', { timeZone: data.zone, timeStyle: 'short' })
  return (
    <details className="mb-4">
      <summary className="cursor-pointer">
        Daily forecasts ? {data.daily_at} {data.zone} ? {data.attempts.length
          ? `${ready} of ${data.attempts.length} models ready`
          : 'No run yet today'}
      </summary>
      <p>Runs through yesterday. Later edits update the live preview and leave saved predictions unchanged.</p>
      {data.attempts.map(a => (
        <p key={a.model_version}>
          <strong>{names[a.model_version] ?? a.model_version}</strong> ? {clock.format(new Date(a.cutoff_at))} ? {a.reason ?? `${a.horizons} of 4 horizons saved`}
        </p>
      ))}
    </details>
  )
}
