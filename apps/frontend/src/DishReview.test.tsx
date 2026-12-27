import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { DishReview } from './DishReview'
import { editRow, groupDishes, questions, resize, resolveRows } from './dishGroups'
import { mealSnapshot, type FoodRow, type MealPhoto } from './mealSession'
import { amount, type Item } from './meals'

function food(id: string, impact = 0, photoId = 'photo', dishName = 'Test bowl'): FoodRow {
  return {
    id, photoId,
    suggestion: {
      food: id, low_g: 80, high_g: 120,
      alternatives: [{ food: 'other', low_g: 60, high_g: 80 }],
      detail: { dish_name: dishName, dish_index: 0, basis: 'ingredients',
        canonical_name: id, preparation: 'cooked', search_terms: [], impact_kcal: impact },
    },
    item: {
      food_name: id, confirmed_weight_g: '100', energy_kcal_100g: '120',
      protein_g_100g: '4', carbohydrate_g_100g: '17', fat_g_100g: '4',
      nutrition_source: 'usda', fdc_id: 12,
    } as Item,
  }
}

describe('dish review', () => {
  it('sums only components and keeps the completed form folded', () => {
    const rows = [food('Rice'), food('Beans')]
    const [dish] = groupDishes(rows)
    const html = renderToStaticMarkup(<DishReview dish={dish} photo={{ id: 'photo' } as MealPhoto}
      photoNumber={1} prompts={[]} change={() => {}} answer={() => {}} />)
    expect(html).toContain('~240 kcal')
    expect(html).toContain('8 g protein')
    expect(html).not.toContain('<details open')
    expect(html).not.toContain('Half serving')
    expect(html).toContain('How much did you eat?')
  })

  it('scales each portion from its base and retains manual edits', () => {
    const half = resize(food('rice'), 0.5)
    const quarter = resize(half, 0.25)
    expect(amount([quarter.item!], 'energy_kcal')).toBe(30)
    const edited = editRow(half, { ...half.item!, confirmed_weight_g: '35' })
    expect(resize(edited, 1).item?.confirmed_weight_g).toBe('70.00')
    expect(resize(edited, 1.5).item?.confirmed_weight_g).toBe('105.00')
  })

  it('keeps two high impact questions across all photos', () => {
    const rows = [food('a', 60), food('b', 130), food('c', 10), food('d', 80, 'second')]
    expect(questions(rows).map((r) => r.id)).toEqual(['b', 'd'])
    expect(questions(rows.slice(2)).map((r) => r.id)).toEqual(['d'])
  })

  it.fails('R1-01 flags a second view of the same bowl with a more specific name', () => {
    const dishes = groupDishes([
      food('noodles', 0, 'a', 'Noodle soup'),
      food('noodles', 0, 'b', 'Beef noodle soup'),
    ])
    expect(dishes.map((dish) => dish.repeat)).toEqual([false, true])
  })

  it('groups within a photo and requires a decision on the second bowl', () => {
    const rows = [food('a'), food('b'), food('c', 0, 'second')]
    const dishes = groupDishes(rows)
    expect(dishes.map((d) => d.rows.length)).toEqual([2, 1])
    expect(dishes[1].repeat).toBe(true)
    rows[2].separate = true
    expect(groupDishes(rows)[1].repeat).toBe(false)
  })

  it('keeps both original photos but counts only the portions the user kept', () => {
    const views = ['a', 'b'].map((id) => {
      const rows = ['noodles', 'beef'].map((name, index) => ({
        ...food(name, 0, id, 'Noodle soup'), id: id + index, index,
      }))
      const photo: MealPhoto = {
        id, file: { name: id } as File,
        estimate: {
          provider: 'gemini', model: 'test', model_version: null, estimated_at: '2025-05-01T12:00:00Z',
          analysis: { items: rows.map((r) => r.suggestion!), uncertainties: [] },
        },
      }
      return { photo, rows }
    })
    const photos = views.map((v) => v.photo)
    const kept = mealSnapshot(photos, views[1].rows)
    expect(kept.estimation?.analysis.items).toHaveLength(4)
    expect(kept.items.map((item) => item.suggestion_index)).toEqual([2, 3])
    expect(amount(kept.items, 'energy_kcal')).toBe(240)

    const both = [...views[0].rows, ...views[1].rows.map((r) => ({ ...r, separate: true }))]
    expect(groupDishes(both).some((dish) => dish.repeat)).toBe(false)
    const meal = mealSnapshot(photos, both)
    expect(meal.items.map((item) => item.suggestion_index)).toEqual([0, 1, 2, 3])
    expect(amount(meal.items, 'energy_kcal')).toBe(480)
  })
})


it('requests the alternative only and preserves the chosen serving and photo index', async () => {
  vi.stubGlobal('window', { location: { origin: 'http://localhost' } })
  const draft = {
    food_name: 'other', provider: 'test', model: 'test', estimated_at: '2026-01-01T00:00:00Z',
    estimate: { assumptions: 'Boiled', energy_kcal_100g: 100, protein_g_100g: 5,
      carbohydrate_g_100g: 20, fat_g_100g: 0 },
  }
  const fetcher = vi.fn(async (_url: URL, _init: RequestInit) => Response.json([{ source: 'ai', draft }]))
  vi.stubGlobal('fetch', fetcher)
  try {
    const row = { ...food('rice'), answer: 'other', index: 4, factor: 0.5 }
    const signal = new AbortController().signal
    const [withoutConsent] = await resolveRows([row], false, signal)
    expect(withoutConsent.item).toBeUndefined()
    const [resolved] = await resolveRows([row], true, signal)
    const [url, request] = fetcher.mock.calls[1]
    expect(url.searchParams.get('consent')).toBe('matching_and_nutrition')
    expect(JSON.parse(String(request.body)).items[0]).toEqual({
      food: 'other', low_g: 60, high_g: 80, alternatives: [],
    })
    expect(resolved.item).toMatchObject({ food_name: 'other', confirmed_weight_g: '35.00',
      suggestion_index: 4, nutrition_source: 'ai_estimated' })
  } finally {
    vi.unstubAllGlobals()
  }
})
