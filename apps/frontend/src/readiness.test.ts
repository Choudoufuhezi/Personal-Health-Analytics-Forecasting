import { describe, expect, it } from 'vitest'
import { assessWeight, dayOffset } from './readiness'

const day = {
  nutrition_logging_status: 'complete' as const,
  weight_kg: 75,
  energy_balance_kcal: 0,
  energy_intake_kcal: 0,
  energy_expenditure_kcal: 2000,
  steps: 0,
  sleep_hours: 7,
}

describe('weight data checks', () => {
  it('counts observed zeros and distinguishes three-way and five-way overlap', () => {
    const result = assessWeight([
      day,
      { ...day, sleep_hours: null },
      { ...day, energy_balance_kcal: null },
      { ...day, weight_kg: null },
    ])
    expect(result.pairedDays).toBe(2)
    expect(result.completeDays).toBe(1)
    expect(result.checks.map((c) => c.met)).toEqual([true, false, false, false])
  })
  it('does not substitute an older weight for a missing day in the final week', () => {
    const rows = [...Array(14).fill(day), { ...day, weight_kg: null }]
    expect(assessWeight(rows).checks.map((c) => c.met)).toEqual([true, false, true, false])
    expect(assessWeight(rows.slice(0, 7)).checks[1].met).toBe(true)
  })
  it('requires 60 complete days and handles no data', () => {
    expect(assessWeight(Array(59).fill(day)).checks[3].met).toBe(false)
    expect(assessWeight(Array(60).fill(day)).checks.every((c) => c.met)).toBe(true)
    expect(assessWeight([]).checks.some((c) => c.met)).toBe(false)
  })
  it('excludes partial meals even when calories are present', () => {
    const result = assessWeight([{ ...day, nutrition_logging_status: 'partial' }])
    expect(result.pairedDays).toBe(0)
    expect(result.completeDays).toBe(0)
  })
  it('requires one measured weight within the last seven days for persistence', () => {
    const gap = { ...day, weight_kg: null }
    expect(assessWeight([day, ...Array(6).fill(gap)]).checks[0].met).toBe(true)
    expect(assessWeight([day, ...Array(7).fill(gap)]).checks[0].met).toBe(false)
  })
  it('requires a recent reading for exponential smoothing', () => {
    const rows = [...Array(14).fill(day), ...Array(7).fill({ ...day, weight_kg: null })]
    expect(assessWeight(rows).checks[2].met).toBe(false)
    expect(assessWeight(rows.slice(0, -1)).checks[2].met).toBe(true)
  })
  it('positions gaps by calendar day across leap day and DST', () => {
    expect(dayOffset('2024-02-28', '2024-03-11')).toBe(12)
  })
})
