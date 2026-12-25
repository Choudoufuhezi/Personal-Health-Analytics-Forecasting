export type Dataset = 'demo' | 'personal'
export type Reading = number | null

export interface Day {
  date: string
  weight_kg: Reading
  energy_intake_kcal: Reading
  energy_expenditure_kcal: Reading
  energy_balance_kcal: Reading
  protein_g: Reading
  carbohydrate_g: Reading
  fat_g: Reading
  steps: Reading
  active_minutes: Reading
  sleep_hours: Reading
}

interface Trend {
  date: string
  weight_ma_7d: Reading
  weight_observations_7d: number
}

type Feature = 'intake' | 'expenditure' | 'balance' | 'steps' | 'sleep' | 'active_minutes'
type DailyFeatures = Record<`${Feature}_ma_7d`, Reading> & Record<`${Feature}_observations_7d`, number>

export type Row = { nutrition_logging_status: import('./readiness').LoggingStatus } & Day & Omit<Trend, 'date'> & DailyFeatures
export type Metric = Exclude<keyof Day, 'date'>
export interface Coverage {
  metric: string
  observed_days: number
  expected_days: number
  missing_days: number
  coverage_pct: number
  last_observed: string | null
  longest_gap_days: number
  gaps: { start: string; end: string; days: number }[]
}

export async function read<T>(path: string, dataset: Dataset, signal: AbortSignal, range = {}) {
  const params = new URLSearchParams({ dataset, ...range })
  const response = await fetch('/api/v1/' + path + '?' + params, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Dashboard request failed')
  return response.json() as Promise<T>
}

export async function history(dataset: Dataset, signal: AbortSignal) {
  const [profile, weeks] = await Promise.all([
    read<{ hide_weight: boolean }>('profile', dataset, signal),
    read<{ first_date: string; last_date: string }[]>('analytics/weekly', dataset, signal),
  ])
  return { hidden: profile.hide_weight, first: weeks[0]?.first_date, last: weeks.at(-1)?.last_date }
}

export async function overview(
  dataset: Dataset,
  start: string,
  end: string,
  hidden: boolean,
  signal: AbortSignal,
) {
  const range = { start, end }
  const [days, trends, coverage] = await Promise.all([
    read<(Pick<Row, 'nutrition_logging_status'> & Day & DailyFeatures)[]>('analytics/daily', dataset, signal, range),
    hidden ? [] : read<Trend[]>('analytics/body-trends', dataset, signal, range),
    read<Coverage[]>('analytics/quality', dataset, signal, range),
  ])

  const byDate = new Map(trends.map((t) => [t.date, t]))
  const rows: Row[] = days.map((day) => {
    const trend = byDate.get(day.date)
    return {
      ...day,
      weight_kg: hidden ? null : day.weight_kg,
      weight_ma_7d: trend?.weight_ma_7d ?? null,
      weight_observations_7d: trend?.weight_observations_7d ?? 0,
    }
  })
  return { rows, coverage: coverage.filter((c) => !hidden || c.metric !== 'weight') }
}

// ISO calendar dates are labels, not instants in the browser's timezone.
export function shift(date: string, days: number) {
  const value = new Date(date)
  value.setUTCDate(value.getUTCDate() + days)
  return value.toISOString().slice(0, 10)
}

// Chart-only marker. Never extend the observation calendar or recompute the trailing window.
export function nextWeightReference(last: Pick<Row, 'date' | 'weight_ma_7d'>) {
  if (last.weight_ma_7d === null) return null
  return { date: shift(last.date, 1), reference: last.weight_ma_7d }
}

export function dateLabel(date: string, year = false) {
  return new Date(date).toLocaleDateString('en-US', {
    timeZone: 'UTC',
    month: 'short',
    day: 'numeric',
    year: year ? 'numeric' : undefined,
  })
}

export function average(rows: Day[], key: Metric) {
  const values = rows.map((row) => row[key]).filter((value) => value !== null)
  const count = values.length
  return { count, mean: count ? values.reduce((a, b) => a + b, 0) / count : null }
}

export function number(value: Reading, digits = 0, signed = false) {
  if (value === null) return '—'
  return value.toLocaleString('en-US', {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
    signDisplay: signed ? 'exceptZero' : 'auto',
  })
}
