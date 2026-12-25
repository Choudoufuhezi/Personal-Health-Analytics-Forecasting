import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { number } from './health'

type Review = { meal_ids: string[]; review_id: number; complete: boolean; kcal: number }

export function MealDayReview({ initial }: { initial: string }) {
  const [day, setDay] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const cache = useQueryClient()
  const url = '/api/v1/nutrition/' + day + '/review?dataset=personal'
  const review = useQuery({
    queryKey: ['review', 'personal', day],
    enabled: !!day,
    queryFn: async ({ signal }) => {
      const response = await fetch(url, { signal, cache: 'no-store' })
      if (response.status === 404) return null
      if (!response.ok) throw Error()
      return (await response.json()) as Review
    },
  })

  async function toggle(snapshot: Review) {
    setBusy(true)
    setError('')
    try {
      const response = await fetch(url, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          meal_ids: snapshot.meal_ids,
          review_id: snapshot.review_id,
          complete: !snapshot.complete,
        }),
      })
      if (!response.ok) throw Error()
      cache.setQueryData(['review', 'personal', day], await response.json())
      await cache.invalidateQueries({ predicate: (query) => query.queryKey[1] === 'personal' })
    } catch {
      setError('Could not save. Check the latest meals and try again.')
      await review.refetch()
    } finally {
      setBusy(false)
    }
  }

  const snapshot = review.data
  return (
    <div className="mt-3">
      <div className="flex flex-wrap items-center gap-3">
        <label>
          Review day{' '}
          <input type="date" value={day} disabled={busy} onChange={(event) => {
            setDay(event.target.value)
            setError('')
          }} />
        </label>
        {snapshot && (
          <>
            <span role="status">
              {snapshot.meal_ids.length} logged · {number(snapshot.kcal)} kcal ·{' '}
              {snapshot.complete ? 'Complete' : 'Partial'}
            </span>
            <button disabled={busy || review.isFetching} onClick={() => toggle(snapshot)}>
              {snapshot.complete ? 'Reopen day' : 'Mark day complete'}
            </button>
          </>
        )}
      </div>
      {snapshot && !snapshot.complete && <p>Confirm only after logging all food and drinks for this day.</p>}
      {snapshot === null && <p>Review requires meals with calories and no whole-day calorie override.</p>}
      {review.isError && <button onClick={() => review.refetch()}>Retry loading day</button>}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
