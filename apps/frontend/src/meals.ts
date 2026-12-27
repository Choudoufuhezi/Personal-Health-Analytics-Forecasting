export type Candidate = { food: string; low_g: number; high_g: number }
export type DishLink = {
  dish_index: number
  dish_name: string
  basis: 'whole' | 'ingredients'
  canonical_name: string
  preparation: string
  search_terms: string[]
  impact_kcal: number
}
export type Suggestion = Candidate & { alternatives: Candidate[]; detail?: DishLink | null }
export type Vision = { destination: string; provider: string; model: string }
export interface Estimate {
  provider: string
  model: string
  model_version: string | null
  estimated_at: string
  analysis: { items: Suggestion[]; uncertainties: string[] }
}

export type Match = { fdc_id: number; food_name: string }
export const metrics = ['energy_kcal', 'protein_g', 'carbohydrate_g', 'fat_g'] as const
export type Metric = (typeof metrics)[number]
type Source = 'ai_estimated' | 'usda' | 'manual'
type NutritionReview = {
  provider: string
  model: string
  estimated_at: string
  assumptions: string
  confirmed: true
}
export type NutritionDraft = Omit<NutritionReview, 'confirmed' | 'assumptions'> & {
  food_name: string
  estimate: Record<`${Metric}_100g`, number> & { assumptions: string }
}
export type Item = {
  food_name: string
  fdc_id: number | null
  nutrition_source: Source
  ai_nutrition?: NutritionReview | null
  confirmed_weight_g: string
  suggestion_index: number | null
  retrieved_at: string | null
} & Record<`${Metric}_100g`, string | null>

export interface Receipt {
  id: string
  meal_type: string
  local_date: string
  consumed_at: string
  zone: string
  totals: Record<Metric, string | null>
  items: Pick<Item, 'food_name' | 'confirmed_weight_g' | 'nutrition_source'>[]
}

export function confirmEstimate(draft: NutritionDraft, grams: string, index?: number): Item {
  const { food_name, estimate, ...origin } = draft
  return {
    food_name,
    confirmed_weight_g: grams,
    suggestion_index: index ?? null,
    nutrition_source: 'ai_estimated',
    ai_nutrition: { ...origin, assumptions: estimate.assumptions, confirmed: true },
    fdc_id: null,
    retrieved_at: null,
    energy_kcal_100g: String(estimate.energy_kcal_100g),
    protein_g_100g: String(estimate.protein_g_100g),
    carbohydrate_g_100g: String(estimate.carbohydrate_g_100g),
    fat_g_100g: String(estimate.fat_g_100g),
  }
}

export function gramsValid(text: string) {
  return /^\d+(\.\d{1,2})?$/.test(text) && Number(text) > 0 && Number(text) <= 10000
}

export function amount(items: Item[], key: Metric) {
  if (!items.length) return null
  let total = 0
  for (const item of items) {
    const value = item[`${key}_100g`]
    if (value == null || !gramsValid(item.confirmed_weight_g)) return null
    total += (Number(value) * Number(item.confirmed_weight_g)) / 100
  }
  return total
}

export function localTime(zone: string, instant = new Date()) {
  const format = new Intl.DateTimeFormat('sv-SE', {
    timeZone: zone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
  return format.format(instant).replace(' ', 'T')
}

export function photoProblem(file: File) {
  if (!['image/jpeg', 'image/png'].includes(file.type)) return 'Choose a JPEG or PNG photo.'
  if (!file.size || file.size > 10_000_000) return 'Choose a non-empty photo up to 10 MB.'
  return ''
}

export async function mealRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const url = new URL('/api/v1/meals' + path, window.location.origin)
  url.searchParams.set('dataset', 'personal')
  const response = await fetch(url, {
    cache: 'no-store',
    ...options,
  })
  if (!response.ok) {
    if (response.status === 502 && path.startsWith('/analyze')) {
      const failure = await response.json().catch(() => null)
      if (failure?.detail === 'Vision schema too complex') {
        throw new Error('The model rejected the app’s response format. Changing the photo will not help.')
      }
      throw new Error('Photo analysis failed before nutrition lookup. Retry or add foods manually.')
    }
    const errors: Record<number, string> = {
      401: 'Your session expired. Sign in again.',
      403: 'Access denied. Use the local dashboard.',
      409: 'This submission has changed. Check recent meals before trying again.',
      413: 'Choose a photo up to 10 MB.',
      415: 'Choose a JPEG or PNG photo.',
      422: path.startsWith('/analyze')
        ? 'Choose a valid still JPEG or PNG up to 25 megapixels.'
        : 'Check the time, foods and portion sizes.',
      429: 'Request limit reached. Please try later.',
      502: 'The provider could not complete this request. Try again or choose another food.',
      503: path.startsWith('/vision')
        ? 'Photo analysis is not configured. You can still search for food.'
        : 'Service unavailable. Please try again.',
      504: 'The provider timed out. Please try again.',
    }
    throw new Error(errors[response.status] ?? 'Request failed. Please try again.')
  }
  return response.json()
}

export function post(data: unknown, id?: string): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(id ? { 'Idempotency-Key': id } : {}) },
    body: JSON.stringify(data),
  }
}

export const message = (error: unknown) =>
  error instanceof TypeError
    ? 'Connection failed. Check your network and retry.'
    : error instanceof Error
      ? error.message
      : 'Please try again.'
