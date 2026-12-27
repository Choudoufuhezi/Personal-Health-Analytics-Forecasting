import { ChevronDown, Trash2 } from 'lucide-react'
import { FoodReview } from './FoodReview'
import { Thumbnail } from './MealPhotos'
import { editRow, resize, type Dish } from './dishGroups'
import { number } from './health'
import type { FoodRow, MealPhoto } from './mealSession'
import { amount, gramsValid, type Vision } from './meals'

type Props = {
  dish: Dish
  photo: MealPhoto
  photoNumber: number
  prompts: FoodRow[]
  vision?: Vision
  change: (rows: FoodRow[]) => void
  answer: (row: FoodRow, food?: string) => void
}

export function DishReview({ dish, photo, photoNumber, prompts, vision, change, answer }: Props) {
  const { name, rows } = dish
  const items = rows.flatMap((row) => row.item ? [row.item] : [])
  const missing = rows.length - items.length
  const complete = !missing && items.every((item) => gramsValid(item.confirmed_weight_g))
  const needsEdit = (row: FoodRow) => !row.item
  const factor = rows[0].factor ?? 1
  const ai = items.filter((item) => item.ai_nutrition).length
  function editor(row: FoodRow) {
    return (
      <FoodReview key={row.id + (row.answer ?? '')} row={row} position={rows.indexOf(row) + 1}
        photoNumber={0} repeatOf={0} vision={vision}
        remove={() => change(rows.filter((r) => r.id !== row.id))}
        update={(item) => change(rows.map((r) => r.id === row.id ? editRow(r, item) : r))} />
    )
  }
  return (
    <article className="dish" aria-label={name}>
      <header>
        <Thumbnail file={photo.file} label={'Photo ' + photoNumber} />
        <div>
          <small>Photo {photoNumber} &middot; {rows.length === 1 ? '1 food' : rows.length + ' foods'}</small>
          <h3>{name}</h3>
        </div>
        <button aria-label={'Remove ' + name} onClick={() => change([])}><Trash2 size={17} /></button>
      </header>
      {dish.repeat ? (
        <div className="meal-notice">
          <strong>Another view of the same portion?</strong>
          <div className="flex gap-2 flex-wrap">
            <button onClick={() => change([])}>Skip duplicate</button>
            <button className="meal-secondary" onClick={() => change(rows.map((r) => ({ ...r, separate: true })))}>
              Keep separate
            </button>
          </div>
        </div>
      ) : (
        <>
          <p className="dish-list">
            {rows.map((r) => r.matchedName ?? r.item?.food_name ?? (r.answer || r.suggestion?.food)).join(' · ')}
          </p>
          {complete && (
            <>
              <div className="dish-energy" aria-live="polite">
                <strong>~{number(amount(items, 'energy_kcal'))} kcal</strong>
                <span>{number(amount(items, 'protein_g'))} g protein &middot; {number(amount(items, 'carbohydrate_g'))} g carbs &middot; {number(amount(items, 'fat_g'))} g fat</span>
              </div>
              <div className="split">
                <strong>How much did you eat?</strong>
                <span>{factor} &times; pictured</span>
              </div>
              <div className="dish-portions" role="group" aria-label={'Portion of ' + name}>
                {[0.25, 0.5, 0.75, 1, factor + 1].map((size, i) => {
                  const scaled = rows.map((row) => resize(row, size))
                  return (
                    <button key={i} aria-pressed={size === factor}
                      disabled={scaled.some((r) => !gramsValid(r.item!.confirmed_weight_g))}
                      onClick={() => change(scaled)}>
                      {['\u00bc', '\u00bd', '\u00be', '1', '+1'][i]}
                    </button>
                  )
                })}
              </div>
            </>
          )}
          {rows.filter((row) => prompts.includes(row)).map((row) => {
            const suggestion = row.suggestion!
            return (
              <div key={row.id} className="dish-question">
                <strong>Which looks closer?</strong>
                <div className="food-options">
                  {[suggestion, ...suggestion.alternatives].map(({ food }) => (
                    <button key={food} aria-pressed={(row.answer ?? suggestion.food) === food}
                      onClick={() => answer(row, food)}>{food}</button>
                  ))}
                  <button aria-pressed={row.answer === ''} onClick={() => answer(row, '')}>Not sure</button>
                </div>
                {row.answer === '' && <small>Using the first suggestion as an estimate.</small>}
              </div>
            )
          })}
          {!!ai && <small>{ai} AI nutrition {ai === 1 ? 'estimate' : 'estimates'} included</small>}
          {!!missing && (
            <details className="dish-missing" open={rows.some((row) => row.editing)}>
              <summary>Review {missing} unmatched {missing === 1 ? 'food' : 'foods'} <ChevronDown size={16} /></summary>
              {rows.filter(needsEdit).map(editor)}
            </details>
          )}
          {rows.some((row) => !needsEdit(row)) && (
            <details open={items.some((i) => !gramsValid(i.confirmed_weight_g))}>
              <summary>Edit foods & sources <ChevronDown size={16} /></summary>
              {rows.filter((row) => !needsEdit(row)).map(editor)}
            </details>
          )}
        </>
      )}
    </article>
  )
}
