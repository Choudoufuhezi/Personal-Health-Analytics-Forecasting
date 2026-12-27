import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import Forecast from './Forecast'
import type { Row } from './health'
import type { Preview } from './projection'

const unavailable: Preview = {
  origin: '2025-05-01', baseline_kg: null, baseline_date: null,
  points: [{
    horizon_days: 7, target_date: '2025-05-08', pairs: 0, missing_pairs: 60,
    predicted_kg: null, change_kg: null, radius_kg: null,
    reason: 'No measured weight in the last seven completed days.',
  }],
}

function renderForecast(rowDate: string, preview?: Preview) {
  const cache = new QueryClient()
  if (preview) cache.setQueryData(['weight-preview', 'personal', undefined, 'ridge'], preview)
  const row = { date: rowDate, weight_kg: 75, weight_ma_7d: null } as Row
  return renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <Forecast dataset="personal" rows={[row]} />
    </QueryClientProvider>,
  )
}

it('waits for the preview before displaying a baseline', () => {
  const html = renderForecast('2025-04-30')
  expect(html).toContain('Calculating projections')
  expect(html).not.toContain('Baseline')
})

it.each(['2025-04-19', '2025-05-01'])('never substitutes a row from %s for a missing baseline', (date) => {
  const html = renderForecast(date, unavailable)
  expect(html).toContain(unavailable.points[0].reason)
  expect(html).not.toContain('Baseline')
  expect(html).not.toContain('Change %')
  expect(html).not.toContain('Save forecast')
})

it('uses the completed-day baseline even when a newer measurement is visible', () => {
  const html = renderForecast('2025-05-01', {
    ...unavailable, baseline_date: '2025-04-30', baseline_kg: 76, save_key: 'fictional',
    points: [{ ...unavailable.points[0], pairs: 60, missing_pairs: 0,
      predicted_kg: 74.5, change_kg: -1.5, reason: null }],
  })
  expect(html).toContain('Baseline 76.00 kg measured Apr 30, 2025')
  expect(html).toContain('74.50 kg')
  expect(html).toContain('Change %')
  expect(html).toContain('Save forecast')
})
