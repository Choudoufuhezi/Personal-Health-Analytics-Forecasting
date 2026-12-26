import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { ForecastSchedule } from './ForecastSchedule'

function statusMarkup(attempts: unknown[], visible = true) {
  const cache = new QueryClient()
  cache.setQueryData(['forecast-status', 'personal'], {
    zone: 'America/New_York', daily_at: '08:00', local_date: '2026-01-01', revision: 5, attempts,
  })
  return renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <ForecastSchedule visible={visible} />
    </QueryClientProvider>,
  )
}

it('shows the profile clock and distinguishes a missed start from unavailable inputs', () => {
  expect(statusMarkup([])).toContain('No run yet today')
  const cutoff_at = '2026-01-01T14:20:00Z'
  const html = statusMarkup([
    { model_version: 'ridge-v1', cutoff_at, status: 'ready', horizons: 2 },
    { model_version: 'ols-v1', cutoff_at, status: 'insufficient', reason: 'Missing weight.' },
  ])
  for (const label of ['08:00 America/New_York', '1 of 2 models ready', '09:20', '2 of 4 horizons saved', 'Missing weight.']) {
    expect(html).toContain(label)
  }
  expect(statusMarkup([], false)).toBe('')
})
