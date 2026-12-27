import type { FoodRow } from './mealSession'
import { confirmEstimate, mealRequest, post, type Item, type NutritionDraft } from './meals'

type Resolution = {
  source: 'library' | 'usda' | 'ai' | 'review'
  item?: Item | null
  draft?: NutritionDraft | null
}

export interface Dish {
  key: string
  name: string
  rows: FoodRow[]
  repeat: boolean
}

function dishKey(name: string) {
  return name.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim().split(' ').sort().join(' ')
}

export function groupDishes(rows: FoodRow[]) {
  const dishes = new Map<string, Dish>()
  const seen = new Map<string, string>()
  for (const row of rows) {
    const detail = row.suggestion?.detail
    if (!detail || !row.photoId) continue
    const key = row.photoId + '/' + detail.dish_index
    const name = detail.dish_name
    const previous = seen.get(dishKey(name))
    if (!dishes.has(key)) {
      const repeat = !!previous && previous !== row.photoId && !row.separate
      dishes.set(key, { key, name, rows: [], repeat })
      seen.set(dishKey(name), row.photoId)
    }
    dishes.get(key)!.rows.push(row)
  }
  return [...dishes.values()]
}

export function questions(rows: FoodRow[]) {
  const impact = (r: FoodRow) => r.suggestion?.detail?.impact_kcal ?? 0
  return rows
    .filter((r) => r.suggestion?.alternatives.length && impact(r) >= 50)
    .sort((a, b) => impact(b) - impact(a))
    .slice(0, 2)
}

// Always scale from the original pictured portion, including after a manual correction.
export function resize(row: FoodRow, factor: number): FoodRow {
  if (!row.item) return row
  const baseGrams = row.baseGrams ?? Number(row.item.confirmed_weight_g) / (row.factor ?? 1)
  const item = { ...row.item, confirmed_weight_g: (baseGrams * factor).toFixed(2) }
  return { ...row, baseGrams, factor, item }
}

export function editRow(row: FoodRow, item?: Item): FoodRow {
  const baseGrams = item ? Number(item.confirmed_weight_g) / (row.factor ?? 1) : undefined
  return {
    ...row, item, baseGrams, editing: !item,
    matchedName: item ? row.matchedName : undefined,
    fromLibrary: !!item && row.fromLibrary,
  }
}

export async function resolveRows(rows: FoodRow[], fallback: boolean, signal: AbortSignal) {
  if (!rows.length) return []
  const items = rows.map((row) => {
    const suggestion = row.suggestion!
    const alternative = suggestion.alternatives.find((option) => option.food === row.answer)
    return alternative ? { ...alternative, alternatives: [] } : suggestion
  })
  const consent = fallback ? 'matching_and_nutrition' : 'matching'
  const results = await mealRequest<Resolution[]>('/foods/resolve?consent=' + consent, {
    ...post({ items }), signal,
  })
  return rows.map((row, i) => {
    const result = results[i]
    const grams = String((items[i].low_g + items[i].high_g) / 2)
    const draft = fallback && result?.draft
    const item = draft ? confirmEstimate(draft, grams, row.index) : result?.item
    if (!item) return { ...row, item: undefined, baseGrams: undefined, matchedName: undefined, fromLibrary: false }
    const baseGrams = Number(item.confirmed_weight_g)
    return resize({
      ...row, item, baseGrams, editing: false,
      matchedName: items[i].food, fromLibrary: result.source === 'library',
    }, row.factor ?? 1)
  })
}
