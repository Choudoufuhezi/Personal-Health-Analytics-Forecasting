import { describe, expect, it, vi } from 'vitest'
import { amount, confirmEstimate, gramsValid, localTime, mealRequest, photoProblem, type Item } from './meals'

const food: Item = {
  nutrition_source: 'usda',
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
  it('scales an approved estimate alongside USDA without assigning it an FDC ID', () => {
    const fallback = confirmEstimate({
      food_name: 'Cooked tofu skin', provider: 'gemini', model: 'test',
      estimated_at: '2026-01-01T00:00:00Z',
      estimate: { energy_kcal_100g: 160, protein_g_100g: 12, carbohydrate_g_100g: 10,
        fat_g_100g: 8, assumptions: 'Rehydrated' },
    }, '50', 0)
    expect(fallback.ai_nutrition?.confirmed).toBe(true)
    expect(fallback.fdc_id).toBeNull()
    expect(fallback.suggestion_index).toBe(0)
    expect(amount([food, fallback], 'energy_kcal')).toBe(180)
  })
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


it('distinguishes rejected vision formats without displaying upstream details', async () => {
  vi.stubGlobal('window', { location: { origin: 'http://localhost' } })
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(Response.json({ detail: 'Vision schema too complex' }, { status: 502 }))
    .mockResolvedValueOnce(new Response('private upstream message', { status: 502 })))
  try {
    await expect(mealRequest('/analyze?consent=vision')).rejects.toThrow('Changing the photo will not help')
    await expect(mealRequest('/analyze?consent=vision')).rejects.toThrow('Photo analysis failed before nutrition lookup')
  } finally {
    vi.unstubAllGlobals()
  }
})
