import { useEffect, useRef, useState } from 'react'
import { Check, Pencil, Search, Trash2 } from 'lucide-react'
import { number } from './health'
import {
  amount,
  confirmEstimate,
  type NutritionDraft,
  type Vision,
  gramsValid,
  mealRequest,
  message,
  post,
  type Candidate,
  type Item,
  type Match,
} from './meals'

import { addServing, type FoodRow } from './mealSession'

interface Props {
  vision?: Vision
  row: FoodRow
  position: number
  photoNumber: number
  repeatOf: number
  update: (item?: Item) => void
  remove: () => void
}

export function FoodReview({ row, vision, position, photoNumber, repeatOf, update, remove }: Props) {
  const { suggestion, item } = row
  const options = suggestion ? [suggestion, ...suggestion.alternatives] : []
  const initial = options.find((option) => option.food === row.answer) ?? suggestion
  const [separate, setSeparate] = useState(false)
  const [serving, setServing] = useState('')
  const [choice, setChoice] = useState<Candidate | undefined>(initial)
  const [query, setQuery] = useState(initial?.food ?? '')
  const [grams, setGrams] = useState(initial ? String((initial.low_g + initial.high_g) / 2 * (row.factor ?? 1)) : '')
  const [matches, setMatches] = useState<Match[]>()
  const [selected, setSelected] = useState<Match>()
  const [searched, setSearched] = useState(false)
  const [draft, setDraft] = useState<NutritionDraft>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  function changeFood(term: string, option?: Candidate) {
    setDraft(undefined)
    setSearched(false)
    setQuery(term)
    setChoice(option)
    setMatches(undefined)
    setSelected(undefined)
    setGrams('')
    setError('')
  }

  async function lookup(match?: Match | 'ai') {
    const request = new AbortController()
    controller.current = request
    setBusy(true)
    setError('')
    try {
      if (match === 'ai') {
        setSelected(undefined)
        const result = await mealRequest<NutritionDraft>('/foods/estimate?consent=nutrition', {
          ...post({ query: query.trim() }),
          signal: request.signal,
        })
        setDraft(result)
      } else if (!match) {
        setDraft(undefined)
        setSearched(true)
        const results = await mealRequest<Match[]>('/foods/search?consent=usda', {
          ...post({ query: query.trim() }),
          signal: request.signal,
        })
        setMatches(results)
        setSelected(undefined)
      } else {
        const result = await mealRequest<{ item: Item }>('/foods/preview?consent=usda', {
          ...post({ fdc_id: match.fdc_id, confirmed_weight_g: grams, suggestion_index: row.index }),
          signal: request.signal,
        })
        update(result.item)
      }
    } catch (e) {
      if (!request.signal.aborted) setError(message(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="food-row">
      {photoNumber > 0 && <small>Photo {photoNumber} · Food {position}</small>}
      <div className="split">
        <strong>{item?.food_name ?? initial?.food ?? 'Food ' + position}</strong>
        <div className="flex gap-1">
          {item && (
            <button
              aria-label={'Change food ' + position}
              onClick={() => {
                setServing('')
                setDraft(undefined)
                setSearched(false)
                update()
                setSelected(undefined)
                setMatches(undefined)
              }}
            >
              <Pencil size={16} /> Change
            </button>
          )}
          <button aria-label={'Remove food ' + position} onClick={remove}>
            <Trash2 size={17} />
          </button>
        </div>
      </div>
      {item ? (
        <>
        <div className="split">
          <label>
            Grams
            <input
              type="number"
              min="0.01"
              max="10000"
              step="0.01"
              inputMode="decimal"
              value={item.confirmed_weight_g}
              onChange={(e) => {
                setServing('')
                update({ ...item, confirmed_weight_g: e.target.value })
              }}
            />
          </label>
          <small>{item.ai_nutrition ? 'AI estimate' : 'USDA'}</small>
          <strong>{number(amount([item], 'energy_kcal'))} kcal</strong>
          {!gramsValid(item.confirmed_weight_g) && (
            <p role="alert">Enter 0.01–10,000 g, up to two decimals.</p>
          )}
        </div>
        {item.ai_nutrition && <p>{item.ai_nutrition.assumptions}</p>}
        {item.fdc_id && <small>{row.fromLibrary ? 'Recently confirmed' : 'USDA'} · FDC {item.fdc_id}</small>}
        {!suggestion?.detail && gramsValid(item.confirmed_weight_g) && (
          <div className="flex gap-2 flex-wrap mt-3">
            {[0.5, 1].map((fraction) => {
              const base = serving || item.confirmed_weight_g
              const total = addServing(item.confirmed_weight_g, base, fraction)
              return (
                <button key={fraction} className="meal-secondary" disabled={!gramsValid(total)}
                  onClick={() => {
                    setServing(base)
                    update({ ...item, confirmed_weight_g: total })
                  }}>
                  + {fraction === 1 ? '1 serving' : 'Half serving'} ({number(Number(base) * fraction, 2)} g)
                </button>
              )
            })}
          </div>
        )}
        </>
      ) : repeatOf > 0 && !separate ? (
        <div className="meal-notice">
          <strong>Same dish as food {repeatOf}?</strong>
          <p>Skip a second view of the same portion. Keep it if you ate another serving.</p>
          <div className="flex gap-2 flex-wrap">
            <button onClick={remove}>Skip duplicate</button>
            <button className="meal-secondary" onClick={() => setSeparate(true)}>Keep separate</button>
          </div>
        </div>
      ) : (
        <fieldset disabled={busy}>
          {!suggestion?.detail && options.length > 1 && (
            <>
              <p>Which food is this? Choose one or enter another food.</p>
              <div className="food-options">
                {options.map((option) => (
                  <button
                    key={option.food}
                    aria-pressed={choice === option}
                    onClick={() => changeFood(option.food, option)}
                  >
                    {choice === option && <Check size={16} />} {option.food} · {option.low_g}–
                    {option.high_g} g
                  </button>
                ))}
              </div>
            </>
          )}
          <form
            className="food-search"
            onSubmit={(e) => {
              e.preventDefault()
              if (query.trim()) void lookup()
            }}
          >
            <label>
              Food name
              <input
                required
                maxLength={120}
                placeholder="e.g. Mango, raw"
                value={query}
                onChange={(e) => changeFood(e.target.value)}
              />
            </label>
            <button className="meal-secondary" disabled={!query.trim()}>
              <Search size={16} /> Search USDA
            </button>
          </form>
          {matches && !matches.length && (
            <p role="status">No matches. Try a simpler food name in English.</p>
          )}
          {matches && matches.length > 0 && (
            <>
              <label>
                USDA match
                <select
                  value={selected?.fdc_id ?? ''}
                  onChange={(e) => {
                    setDraft(undefined)
                    setError('')
                    setSelected(matches.find((m) => m.fdc_id === Number(e.target.value)))
                  }}
                >
                  <option value="">Choose a match</option>
                  {matches.map((m) => (
                    <option key={m.fdc_id} value={m.fdc_id}>
                      {m.food_name}
                    </option>
                  ))}
                </select>
              </label>
              {selected && <p>{selected.food_name}</p>}
            </>
          )}
          {choice && (
            <p>
              Estimated portion · {choice.low_g}–{choice.high_g} g
            </p>
          )}
          {searched && vision && !draft && (
            <div className="meal-notice">
              <strong>No suitable USDA match?</strong>
              <p>Send only the food name above to {vision.provider} ({vision.model}) at {vision.destination}.
                Include how it was prepared. No photo is sent for this estimate.</p>
              <button type="button" className="meal-secondary" onClick={() => void lookup('ai')}>
                Estimate with AI
              </button>
            </div>
          )}
          {draft && (
            <div className="meal-notice" role="status">
              <strong>AI estimate for {draft.food_name} per 100 g</strong>
              <p>{draft.estimate.energy_kcal_100g} kcal · {draft.estimate.protein_g_100g} g protein ·{' '}
                {draft.estimate.carbohydrate_g_100g} g carbs · {draft.estimate.fat_g_100g} g fat</p>
              <p>{draft.estimate.assumptions}</p>
              <p>Unverified. Check the preparation and portion before accepting.</p>
              <button type="button" onClick={() => setDraft(undefined)}>Discard estimate</button>
            </div>
          )}
          {(selected || draft) && (
            <form
              className="food-search"
              onSubmit={(e) => {
                e.preventDefault()
                if (!gramsValid(grams)) return
                if (draft) update(confirmEstimate(draft, grams, row.index))
                else if (selected) void lookup(selected)
              }}
            >
              <label>
                Grams
                <input
                  required
                  type="number"
                  min="0.01"
                  max="10000"
                  step="0.01"
                  inputMode="decimal"
                  value={grams}
                  placeholder="Enter weight"
                  onChange={(e) => setGrams(e.target.value)}
                />
              </label>
              <button className="primary" disabled={!gramsValid(grams)}>
                {draft ? 'Accept AI estimate' : 'Preview portion'}
              </button>
            </form>
          )}
          {draft && gramsValid(grams) && (
            <p>Estimated portion: {number(draft.estimate.energy_kcal_100g * Number(grams) / 100)} kcal</p>
          )}
          {busy && <p role="status">Looking up food…</p>}
          {error && <p role="alert">{error}</p>}
        </fieldset>
      )}
    </article>
  )
}
