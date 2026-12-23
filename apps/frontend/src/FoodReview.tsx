import { useEffect, useRef, useState } from 'react'
import { Check, Pencil, Search, Trash2 } from 'lucide-react'
import { number } from './health'
import {
  amount,
  gramsValid,
  mealRequest,
  message,
  post,
  type Candidate,
  type Item,
  type Match,
  type Suggestion,
} from './meals'

export type FoodRow = { id: string; index?: number; suggestion?: Suggestion; item?: Item }

interface Props {
  row: FoodRow
  position: number
  update: (item?: Item) => void
  remove: () => void
}

export function FoodReview({ row, position, update, remove }: Props) {
  const { suggestion, item } = row
  const options = suggestion ? [suggestion, ...suggestion.alternatives] : []
  const initial = options.length === 1 ? suggestion : undefined
  const [choice, setChoice] = useState<Candidate | undefined>(initial)
  const [query, setQuery] = useState(initial?.food ?? '')
  const [grams, setGrams] = useState('')
  const [matches, setMatches] = useState<Match[]>()
  const [selected, setSelected] = useState<Match>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  function changeFood(term: string, option?: Candidate) {
    setQuery(term)
    setChoice(option)
    setMatches(undefined)
    setSelected(undefined)
    setGrams('')
    setError('')
  }

  async function lookup(match?: Match) {
    const request = new AbortController()
    controller.current = request
    setBusy(true)
    setError('')
    try {
      if (!match) {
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
      <div className="split">
        <strong>{item ? item.food_name : 'Food ' + position}</strong>
        <div className="flex gap-1">
          {item && (
            <button
              aria-label={'Change food ' + position}
              onClick={() => {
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
              onChange={(e) => update({ ...item, confirmed_weight_g: e.target.value })}
            />
          </label>
          <strong>{number(amount([item], 'energy_kcal'))} kcal</strong>
          {!gramsValid(item.confirmed_weight_g) && (
            <p role="alert">Enter 0.01–10,000 g, up to two decimals.</p>
          )}
        </div>
      ) : (
        <fieldset disabled={busy}>
          {options.length > 1 && (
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
                  onChange={(e) => setSelected(matches.find((m) => m.fdc_id === Number(e.target.value)))}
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
          {selected && (
            <form
              className="food-search"
              onSubmit={(e) => {
                e.preventDefault()
                if (gramsValid(grams)) void lookup(selected)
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
                Preview portion
              </button>
            </form>
          )}
          {busy && <p role="status">Looking up food…</p>}
          {error && <p role="alert">{error}</p>}
        </fieldset>
      )}
    </article>
  )
}
