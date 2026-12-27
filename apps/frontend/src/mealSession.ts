import { photoProblem, type Estimate, type Item, type Suggestion } from './meals'

export const photoLimit = 6
export type MealPhoto = {
  id: string
  file: File
  estimate?: Estimate
  error?: string
}

export type FoodRow = {
  id: string
  photoId?: string
  index?: number
  suggestion?: Suggestion
  item?: Item
  baseGrams?: number
  factor?: number
  separate?: boolean
  fromLibrary?: boolean
  matchedName?: string
  editing?: boolean
  answer?: string
}

// A lookup can finish after the user edits or removes one of its original rows.
export function mergeRows(current: FoodRow[], original: FoodRow[], next: FoodRow[]) {
  const changed = new Map(next.map((r) => [r.id, r]))
  const before = new Map(original.map((r) => [r.id, r]))
  return current.flatMap((r) => {
    if (before.get(r.id) !== r) return [r]
    const replacement = changed.get(r.id)
    return replacement ? [replacement] : []
  })
}

export function addPhotos(current: MealPhoto[], files: File[]) {
  const photos = [...current]
  const issues = new Set<string>()
  for (const file of files) {
    const issue = photoProblem(file)
    if (issue) issues.add(issue)
    else if (photos.some(({ file: f }) =>
      f.name === file.name && f.size === file.size && f.lastModified === file.lastModified
    )) issues.add('Skipped a file already in this meal.')
    else if (photos.length >= photoLimit) issues.add('Only six photos fit in a meal.')
    else photos.push({ id: crypto.randomUUID(), file })
  }
  return { photos, error: [...issues].join(' ') }
}

// Keep indexes local while editing. Retry order and photo removal can change the final offsets.
export function mealSnapshot(photos: MealPhoto[], rows: FoodRow[]) {
  const offsets = new Map<string, number>()
  let offset = 0
  const estimates = photos.map((photo) => {
    if (!photo.estimate) throw new Error('Analyze or remove pending photos first.')
    offsets.set(photo.id, offset)
    offset += photo.estimate.analysis.items.length
    return photo.estimate
  })
  const items = rows.map(({ photoId, index, item }) => {
    if (!item) throw new Error('Review all foods first.')
    if (!photoId) return item
    const start = offsets.get(photoId)
    if (start === undefined || index === undefined) throw new Error('Missing source photo.')
    return { ...item, suggestion_index: start + index }
  })
  if (estimates.length < 2) return { items, estimation: estimates[0] }
  const estimation = {
    ...estimates[0],
    analysis: {
      photos: estimates.map(({ analysis, ...info }) => ({
        ...info,
        item_count: analysis.items.length,
        uncertainty_count: analysis.uncertainties.length,
      })),
      items: estimates.flatMap((e) => e.analysis.items),
      uncertainties: estimates.flatMap((e) => e.analysis.uncertainties),
    },
  }
  return { items, estimation }
}

function foodKey(name: string) {
  return name.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
}

export function possibleRepeat(rows: FoodRow[], index: number) {
  const row = rows[index]
  if (!row.suggestion || row.item) return -1
  const key = foodKey(row.suggestion.food)
  return rows.findIndex((other, i) =>
    i < index && other.photoId !== row.photoId &&
    [other.suggestion?.food, other.item?.food_name].some((name) => name && foodKey(name) === key)
  )
}

export function addServing(total: string, serving: string, fraction: number) {
  const cents = Math.round(Number(total) * 100) + Math.round(Number(serving) * fraction * 100)
  return (cents / 100).toFixed(2)
}
