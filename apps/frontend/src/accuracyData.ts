import type { Reading } from './health'

export const statuses = {
  scored: 'Scored',
  pending: 'Pending',
  awaiting: 'Awaiting check',
  missing_target: 'Missing weight',
  insufficient: 'Insufficient data',
}

export type Observation = {
  target: string
  zone: string
  cutoff_at: string
  status: keyof typeof statuses
  reason: string | null
  predicted_kg: Reading
  actual_kg: Reading
  lower_kg: Reading
  upper_kg: Reading
  interval_level: Reading
  shared: boolean
}

type Metrics = { n: number; mae_kg: Reading; rmse_kg: Reading; bias_kg: Reading }

export type Summary = {
  model: string
  available: Metrics
  matched: Metrics
  intervals: { level: number; inside: number; total: number }[]
  history: Observation[]
}

export function errorKg(row: Observation) {
  if (row.status !== 'scored' || row.predicted_kg === null || row.actual_kg === null) return null
  return row.predicted_kg - row.actual_kg
}

export function plotRows(history: Observation[]) {
  // Anchor the chart at the last measured result even for long forecast horizons.
  const latest = history.findIndex(row => row.status === 'scored')
  if (latest < 0) return []
  return history.slice(latest, latest + 45).reverse().map(row => ({
    target: row.target,
    actual: row.actual_kg,
    forecast: row.predicted_kg,
    error: errorKg(row),
  }))
}

export function issueTime(row: Observation) {
  return new Date(row.cutoff_at).toLocaleString('en-US', {
    timeZone: row.zone, month: 'short', day: 'numeric', year: 'numeric',
    hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
  })
}
