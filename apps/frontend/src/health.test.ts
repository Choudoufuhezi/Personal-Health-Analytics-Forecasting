import { describe, expect, it } from 'vitest'
import { average, nextWeightReference, number, shift, type Day } from './health'

describe('calendar windows', () => {
  it('keeps dates independent of time zone and daylight saving', () => {
    expect(shift('2025-03-10', -2)).toBe('2025-03-08')
    expect(shift('2024-03-01', -1)).toBe('2024-02-29')
    expect(shift('2025-01-01', -6)).toBe('2024-12-26')
  })
})

describe('next-day weight reference', () => {
  it('carries the final trailing mean into the next year without adding a measurement', () => {
    const last = { date: '2025-12-31', weight_ma_7d: 76.22 }
    expect(nextWeightReference(last)).toEqual({ date: '2026-01-01', reference: 76.22 })
    expect(last.date).toBe('2025-12-31')
  })

  it('omits the marker if the final average is unavailable', () => {
    expect(nextWeightReference({ date: '2025-12-31', weight_ma_7d: null })).toBeNull()
  })
})

describe('daily averages', () => {
  it('uses paired differences and counts real zeros', () => {
    const rows = [
      { energy_balance_kcal: -200, energy_intake_kcal: 1800 },
      { energy_balance_kcal: null, energy_intake_kcal: 2400 },
      { energy_balance_kcal: 0, energy_intake_kcal: 2100 },
    ] as Day[]
    expect(average(rows, 'energy_balance_kcal')).toEqual({ mean: -100, count: 2 })
    expect(average(rows, 'energy_intake_kcal')).toEqual({ mean: 2100, count: 3 })
  })
  it('keeps partial logged calories without reporting a deficit', () => {
    const rows = [
      { energy_balance_kcal: null, energy_intake_kcal: 922.34, energy_expenditure_kcal: 4815.01 },
      { energy_balance_kcal: null, energy_intake_kcal: 3964.19, energy_expenditure_kcal: null },
    ] as Day[]
    expect(average(rows, 'energy_balance_kcal')).toEqual({ mean: null, count: 0 })
    expect(average(rows, 'energy_intake_kcal').mean).toBeCloseTo(2443.265)
  })
  it('does not invent readings', () => {
    expect(average([], 'weight_kg')).toEqual({ mean: null, count: 0 })
    expect(number(null)).toBe('—')
    expect(number(0)).toBe('0')
  })
})
