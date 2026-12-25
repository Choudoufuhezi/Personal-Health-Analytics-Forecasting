import type { Day } from './health'

export type LoggingStatus = 'complete' | 'partial' | 'unknown' | 'missing'
type Inputs = { nutrition_logging_status: LoggingStatus } & Pick<
  Day,
  'weight_kg' | 'energy_intake_kcal' | 'energy_expenditure_kcal' | 'steps' | 'sleep_hours'
>

// Provisional sample-size checks, scoped to the selected calendar range.
export function assessWeight(rows: Inputs[]) {
  const weights = rows.filter((row) => row.weight_kg !== null)
  const recent = rows.slice(-7).filter((row) => row.weight_kg !== null)
  const paired = weights.filter(
    (row) => row.nutrition_logging_status === 'complete' && row.energy_intake_kcal !== null && row.energy_expenditure_kcal !== null,
  )
  const complete = paired.filter((row) => row.steps !== null && row.sleep_hours !== null)
  const checks = [
    { model: 'Naive forecast', basis: 'Weight in the final 7 days', count: recent.length, minimum: 1 },
    {
      model: '7-day moving average',
      basis: 'Weight in the final 7 days',
      count: recent.length,
      minimum: 7,
    },
    {
      model: 'Exponential smoothing',
      basis: 'Measured days, including one in the final 7 days',
      count: weights.length,
      stale: recent.length === 0,
      minimum: 14,
    },
    {
      model: 'Regression data screen',
      basis: 'Five observed inputs (training pairs vary by horizon)',
      count: complete.length,
      minimum: 60,
    },
  ]
  return {
    pairedDays: paired.length,
    completeDays: complete.length,
    checks: checks.map((check) => ({ ...check, met: !check.stale && check.count >= check.minimum })),
  }
}

export function dayOffset(start: string, date: string) {
  return (Date.parse(date) - Date.parse(start)) / 86_400_000
}
