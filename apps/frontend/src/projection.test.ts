import { describe, expect, it } from 'vitest'
import { band, convert, type Projection } from './projection'

const p: Projection = {
  horizon_days: 7, pairs: 62, missing_pairs: 0, predicted_kg: 76, change_kg: -4,
  target_date: '2026-01-08', radius_kg: 2, reason: null,
}

describe('weight trajectory scales', () => {
  it('anchors both changes to the same measured baseline', () => {
    expect(convert(76, 80, 'Weight')).toBe(76)
    expect(convert(76, 80, 'Change')).toBe(-4)
    expect(convert(76, 80, 'Change %')).toBe(-5)
    expect(convert(80, 80, 'Change')).toBe(0)
  })
  it('leaves missing weights and unavailable ranges blank', () => {
    expect(convert(null, 80, 'Change')).toBeNull()
    expect(convert(80, null, 'Change %')).toBeNull()
    expect(band({ ...p, radius_kg: null }, 80, 'Weight')).toBeNull()
  })
  it('transforms both interval endpoints', () => {
    expect(band(p, 80, 'Change %')).toEqual([-7.5, -2.5])
  })
})
