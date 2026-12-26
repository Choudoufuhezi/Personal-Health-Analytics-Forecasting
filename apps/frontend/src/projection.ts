import type { Reading } from './health'

export type Scale = 'Weight' | 'Change' | 'Change %'
export type Projection = {
  target_date: string
  horizon_days: number
  pairs: number
  missing_pairs: number
  predicted_kg: Reading
  change_kg: Reading
  radius_kg: Reading
  reason: string | null
}

export type Preview = {
  save_key?: string | null
  origin: string
  baseline_date: string | null
  baseline_kg: Reading
  points: Projection[]
}

export function convert(kg: Reading, base: Reading, scale: Scale) {
  if (kg === null || scale === 'Weight') return kg
  if (!base) return null
  return scale === 'Change' ? kg - base : ((kg - base) / base) * 100
}

export function band(point: Projection, base: Reading, scale: Scale) {
  const { predicted_kg: kg, radius_kg: radius } = point
  if (kg === null || radius === null || !base) return null
  return [convert(kg - radius, base, scale), convert(kg + radius, base, scale)]
}
