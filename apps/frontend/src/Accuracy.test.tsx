import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { Report } from './Accuracy'
import { errorKg, plotRows, type Observation, type Summary } from './accuracyData'

const row: Observation = {
  cutoff_at: '2025-01-02T16:00:00Z', zone: 'America/Vancouver', target: '2025-01-09',
  predicted_kg: 79, actual_kg: 80, status: 'scored', reason: null, shared: false,
  lower_kg: null, upper_kg: null, interval_level: null,
}
const pending: Observation = { ...row, actual_kg: null, status: 'pending', target: '2025-01-10' }
const blank = { n: 0, mae_kg: null, rmse_kg: null, bias_kg: null }
const model: Summary = {
  model: 'ridge-v1', history: [pending], intervals: [], matched: blank, available: blank,
}

it('distinguishes unknown outcomes from perfect scores', () => {
  expect(errorKg(pending)).toBeNull()
  expect(errorKg({ ...row, predicted_kg: 80 })).toBe(0)
  expect(errorKg(row)).toBe(-1)
  expect(plotRows([...Array(90).fill(pending), row])[0].target).toBe(row.target)
})

it('shows the first due date before any scores are available', () => {
  const html = renderToStaticMarkup(<Report models={[model]} days={7} manual={false} selected="" setSelected={() => {}} />)
  expect(html).toContain('Next target is Jan 10, 2025')
  expect(html).toContain('No shared scores yet')
  expect(html).not.toContain('0.00 kg')
})

it('keeps manual history separate and reports missing intervals', () => {
  const html = renderToStaticMarkup(<Report manual days={7} selected="" setSelected={() => {}} models={[{
    ...model, history: [row], available: { n: 1, mae_kg: 1, bias_kg: -1, rmse_kg: 1 },
  }]} />)
  expect(html).not.toContain('Model comparison')
  expect(html).toContain('-1.00 kg')
  expect(html).toContain('Interval coverage is unavailable')
})

it('keeps the chosen model visible and highlights only shared MAE', () => {
  const metrics = { n: 1, mae_kg: 1, rmse_kg: 1, bias_kg: 1 }
  const ridge = { ...model, available: metrics, matched: metrics, history: [row] }
  const ols = { ...ridge, model: 'ols-v1', matched: { ...metrics, mae_kg: 0.5 } }
  const html = renderToStaticMarkup(<Report models={[ridge, ols]} days={7} manual={false}
    selected="ols-v1" setSelected={() => {}} />)
  expect(html).toContain('Forecast history · OLS')
  expect(html.match(/Lowest MAE/g)).toHaveLength(1)
})
