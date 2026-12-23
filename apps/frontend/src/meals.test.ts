import { describe, expect, it } from 'vitest'
import { amount, gramsValid, localTime, photoProblem, type Item } from './meals'

const food: Item = {
  fdc_id: 1,
  food_name: 'Sample',
  confirmed_weight_g: '50.00',
  retrieved_at: '2025-01-01T01:00:00Z',
  suggestion_index: null,
  energy_kcal_100g: '200',
  protein_g_100g: '0',
  carbohydrate_g_100g: null,
  fat_g_100g: '4',
}
describe('meal review', () => {
  it('updates the preview from reviewed portions and distinguishes zero from unknown', () => {
    const foods = [food, { ...food, confirmed_weight_g: '25', carbohydrate_g_100g: '1' }]
    expect(amount(foods, 'energy_kcal')).toBe(150)
    expect(amount(foods, 'protein_g')).toBe(0)
    expect(amount(foods, 'carbohydrate_g')).toBeNull()
    expect(amount([{ ...food, confirmed_weight_g: '' }], 'fat_g')).toBeNull()
  })
  it('requires a valid weight for each portion', () => {
    expect(['0.01', '10000', '12.35'].every(gramsValid)).toBe(true)
    expect(['', '0', '-1', '0.001', '10000.01', '1e2'].some(gramsValid)).toBe(false)
  })
  it('uses the profile zone across midnight', () => {
    expect(localTime('America/Vancouver', new Date('2025-01-01T01:00:00Z'))).toBe('2024-12-31T17:00')
  })
  it('checks photo format and size before upload', () => {
    const check = (type: string, size: number) => photoProblem({ type, size } as File)
    expect(check('image/jpeg', 10000000)).toBe('')
    expect(check('image/png', 10000001)).toBeTruthy()
    expect(check('image/jpeg', 0)).toBeTruthy()
    expect(check('image/svg+xml', 100)).toBeTruthy()
  })
})
