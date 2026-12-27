import { describe, expect, it } from 'vitest'
import { addPhotos, addServing, mealSnapshot, mergeRows, possibleRepeat, type MealPhoto } from './mealSession'
import type { Item } from './meals'

const file = (name: string) => ({ name, type: 'image/jpeg', size: 1024, lastModified: 1 } as File)
const rice = { food: 'Rice, cooked', low_g: 50, high_g: 150, alternatives: [] }
const item = { food_name: 'Rice', confirmed_weight_g: '100', suggestion_index: 0 } as Item
function photo(id: string): MealPhoto {
  return {
    id, file: file(id),
    estimate: {
      provider: 'gemini', model: 'test', model_version: null, estimated_at: '2026-01-01T00:00:00Z',
      analysis: { items: [rice], uncertainties: ['Oil'] },
    },
  }
}

describe('meal session', () => {
  it('retains accepted photos, rejects repeats and caps the session at six', () => {
    const original = photo('first')
    const batch = addPhotos([original], [file('first'), ...'abcdef'.split('').map(file)])
    expect(batch.photos).toHaveLength(6)
    expect(batch.photos[0]).toBe(original)
    expect(batch.error).toContain('Skipped')
    expect(batch.error).toContain('six')
  })

  it('keeps the first serving size for repeated additions', () => {
    expect(addServing('100', '100', 0.5)).toBe('150.00')
    expect(addServing('150', '100', 1)).toBe('250.00')
  })

  it('merges a late lookup only into rows unchanged since the request started', () => {
    const original = ['edited', 'deleted', 'waiting'].map((id) => ({ id, suggestion: rice }))
    const edited = { ...original[0], item: { ...item, confirmed_weight_g: '35' } }
    const added = { id: 'manual', item }
    const current = [edited, original[2], added]
    const response = original.map((r) => ({ ...r, item }))
    const merged = mergeRows(current, original, response)
    expect(merged).toEqual([edited, response[2], added])
    expect(mergeRows(merged, [edited], [])).toEqual([response[2], added])
  })

  it('blocks pending retries and remaps the final photo after removing the middle one', () => {
    const a = photo('a')
    const b = photo('b')
    const c = photo('c')
    const rows = [a, c].map(({ id }) => ({ id, photoId: id, index: 0, item }))
    const pending = { ...c, estimate: undefined, error: 'Timeout' }
    expect(() => mealSnapshot([a, b, pending], rows)).toThrow('Analyze or remove')
    expect(mealSnapshot([a, b, c], rows).items[1].suggestion_index).toBe(2)
    expect(mealSnapshot([a, c], rows).items[1].suggestion_index).toBe(1)
    expect(() => mealSnapshot([a], rows)).toThrow('Missing source photo')
  })

  it('flags the same food across photos and leaves both portions for review', () => {
    const rows = [
      { id: '1', suggestion: rice, photoId: 'a', item },
      { id: '2', suggestion: { ...rice, food: 'rice cooked' }, photoId: 'b' },
    ]
    expect(possibleRepeat(rows, 1)).toBe(0)
    expect(possibleRepeat(rows.slice(1), 0)).toBe(-1)
  })

  it('remaps suggestion links after retries and removals without modifying source rows', () => {
    const rows = [{ id: '1', index: 0, photoId: 'b', item }, { id: '2', index: 0, photoId: 'a', item }]
    const a = photo('a')
    const b = photo('b')
    const meal = mealSnapshot([a, b], rows)
    expect(meal.items.map((i) => i.suggestion_index)).toEqual([1, 0])
    expect(meal.estimation?.analysis.items).toHaveLength(2)
    expect(mealSnapshot([b], [rows[0]]).estimation).toEqual(b.estimate)
    expect(item.suggestion_index).toBe(0)
    expect(() => mealSnapshot([{ ...a, estimate: undefined }], rows)).toThrow()
    expect(mealSnapshot([], [{ id: 'manual', item }]).estimation).toBeUndefined()
  })
})
