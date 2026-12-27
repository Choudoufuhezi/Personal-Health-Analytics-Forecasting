import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ChevronDown, Plus, Utensils, X } from 'lucide-react'
import { dateLabel, number, read } from './health'
import { MealDayReview } from './MealDayReview'
import { FoodReview } from './FoodReview'
import { DishReview } from './DishReview'
import { groupDishes, questions, resolveRows } from './dishGroups'
import { MealPhotos } from './MealPhotos'
import { addPhotos, mealSnapshot, possibleRepeat, type FoodRow, type MealPhoto } from './mealSession'
import {
  amount,
  gramsValid,
  localTime,
  mealRequest,
  message,
  metrics,
  post,
  type Estimate,
  type Receipt,
  type Vision,
} from './meals'
import './meals.css'

function MealDialog({ close, saved }: { close: () => void; saved: (receipt: Receipt) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [photos, setPhotos] = useState<MealPhoto[]>([])
  const [fallback, setFallback] = useState(false)
  const [active, setActive] = useState<string>()
  const [rows, setRows] = useState<FoodRow[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState<'analysis' | 'save'>()
  const [when, setWhen] = useState('')
  const [type, setType] = useState('lunch')
  const [discard, setDiscard] = useState(false)
  const [key] = useState(() => crypto.randomUUID())
  const controller = useRef<AbortController | null>(null)
  const profile = useQuery({
    queryKey: ['meal-profile', 'personal'],
    queryFn: ({ signal }) => read<{ timezone: string }>('profile', 'personal', signal),
  })
  const vision = useQuery({
    queryKey: ['vision', 'personal'],
    queryFn: ({ signal }) => mealRequest<Vision>('/vision', { signal }),
    retry: false,
  })
  const zone = profile.data?.timezone
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    return () => {
      controller.current?.abort()
      modal.close()
    }
  }, [])
  useEffect(() => {
    if (!zone) return
    const now = localTime(zone)
    setWhen(now)
    const hour = Number(now.slice(11, 13))
    setType(
      hour < 5
        ? 'snack'
        : hour < 11
          ? 'breakfast'
          : hour < 15
            ? 'lunch'
            : hour < 17
              ? 'snack'
              : 'dinner',
    )
  }, [zone])
  useEffect(() => {
    if (error) dialog.current?.querySelector('.meal-error')?.scrollIntoView({ block: 'nearest' })
  }, [error])

  function cancel() {
    if (busy === 'save') return
    if (photos.length || rows.length) setDiscard(true)
    else close()
  }

  function choose(files: File[]) {
    if (busy) return
    const next = addPhotos(photos, files)
    setError(next.error)
    setPhotos(next.photos)
  }

  function removePhoto(id: string) {
    const count = rows.filter((row) => row.photoId === id).length
    if (count && !window.confirm('Remove this photo and its ' + count + ' food row(s)?')) return
    setRows((current) => current.filter((row) => row.photoId !== id))
    setPhotos((current) => current.filter((photo) => photo.id !== id))
    setError('')
  }

  async function analyze(pending: MealPhoto[]) {
    if (!pending.length || !vision.data || busy) return
    setBusy('analysis')
    setError('')
    const request = new AbortController()
    controller.current = request
    function patch(id: string, changes: Partial<MealPhoto>) {
      setPhotos((current) => current.map((p) => p.id === id ? { ...p, ...changes } : p))
    }
    try {
      for (const photo of pending) {
        if (request.signal.aborted) break
        setActive(photo.id)
        patch(photo.id, { error: undefined })
        try {
          const result = await mealRequest<Estimate>('/analyze?consent=vision', {
            method: 'POST',
            body: photo.file,
            headers: { 'Content-Type': photo.file.type },
            signal: request.signal,
          })
          let added: FoodRow[] = result.analysis.items.map((suggestion, index) => ({
            id: crypto.randomUUID(), photoId: photo.id, suggestion, index,
          }))
          if (added.length && added.every((row) => row.suggestion?.detail)) {
            try {
              added = await resolveRows(added, fallback, request.signal)
            } catch (e) {
              if (request.signal.aborted) break
              setError('Photo recognized. Automatic matching failed. ' + message(e))
            }
          }
          patch(photo.id, { estimate: result })
          setRows((current) => [...current, ...added])
        } catch (e) {
          if (!request.signal.aborted) patch(photo.id, { error: message(e) })
        }
      }
    } finally {
      setActive(undefined)
      setBusy(undefined)
    }
  }

  const dishes = groupDishes(rows)
  const prompts = questions(rows)
  const repeat = dishes.some((dish) => dish.repeat)
  const unmatched = rows.filter((row) => row.suggestion?.detail && !row.item && !row.editing)
  const photosReady = photos.length > 0 && photos.every((p) => p.estimate?.analysis.items.length)
  function replaceRows(original: FoodRow[], next: FoodRow[]) {
    const changed = new Map(next.map((r) => [r.id, r]))
    const before = new Map(original.map((r) => [r.id, r]))
    setRows((current) => current.flatMap((r) => {
      if (before.get(r.id) !== r) return [r]
      const replacement = changed.get(r.id)
      return replacement ? [replacement] : []
    }))
  }

  async function rematch(targets: FoodRow[], allowAI: boolean, answer?: string) {
    if (busy) return
    const request = new AbortController()
    controller.current = request
    setBusy('analysis')
    setError('')
    try {
      for (let i = 0; i < targets.length; i += 20) {
        const batch = targets.slice(i, i + 20)
        const input = answer === undefined ? batch : batch.map((r) => ({ ...r, answer }))
        const resolved = await resolveRows(input, allowAI, request.signal)
        replaceRows(batch, resolved)
        if (resolved.some((r) => !r.item)) setError('Some foods still need review. Edit or remove them below.')
      }
    } catch (e) {
      if (!request.signal.aborted) setError(message(e))
    } finally {
      setBusy(undefined)
    }
  }

  const items = rows.flatMap((row) => (row.item ? [row.item] : []))
  const ready =
    !repeat && photos.every((p) => p.estimate) && rows.length <= 100 &&
    items.length > 0 &&
    items.length === rows.length &&
    items.every((i) => gramsValid(i.confirmed_weight_g))
  async function save() {
    if (!ready || !zone || !when || busy) return
    setBusy('save')
    setError('')
    try {
      const receipt = await mealRequest<Receipt>(
        '',
        post({ consumed_at: when, zone, meal_type: type, ...mealSnapshot(photos, rows) }, key),
      )
      saved(receipt)
    } catch (e) {
      setError(message(e))
      setBusy(undefined)
    }
  }
  const reviewing = photos.some((p) => p.estimate) || rows.length > 0
  return (
    <dialog
      ref={dialog}
      className="meal-dialog"
      aria-labelledby="meal-title"
      onCancel={(e) => {
        e.preventDefault()
        cancel()
      }}
    >
      <div className="split meal-heading">
        <h2 id="meal-title">{reviewing ? 'Review meal' : 'Log a meal'}</h2>
        <button aria-label="Close meal" disabled={busy === 'save'} onClick={cancel}>
          <X size={20} />
        </button>
      </div>
      {discard && (
        <div className="meal-body">
          <h2>Discard this meal?</h2>
          <p>Your unsaved changes will be lost.</p>
          <div className="split mt-4">
            <button onClick={() => setDiscard(false)}>Keep editing</button>
            <button className="primary" onClick={close}>
              Discard meal
            </button>
          </div>
        </div>
      )}
      <div hidden={discard}>
        <fieldset className="meal-body" disabled={!!busy}>
          <details key={photosReady ? 'time' : 'choose-time'} open={!photosReady}>
            <summary>{photosReady ? type + ' · ' + when.replace('T', ' ') : 'Meal & time'} <ChevronDown size={16} /></summary>
            <div className="meal-fields">
              <label>
                Meal
                <select value={type} onChange={(e) => setType(e.target.value)}>
                  {['Breakfast', 'Lunch', 'Dinner', 'Snack', 'Other'].map((name) => (
                    <option key={name} value={name.toLowerCase()}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Date and time
                <input
                  type="datetime-local"
                  required
                  value={when}
                  onChange={(e) => setWhen(e.target.value)}
                />
              </label>
            </div>
            {zone && <small>{zone}</small>}
          </details>
          {profile.isError && (
            <div role="alert">
              Could not load your time zone. <button onClick={() => profile.refetch()}>Retry</button>
            </div>
          )}
          <details key={photosReady ? 'done' : 'pending'} open={!photosReady}>
            <summary>{photosReady ? 'Photos & analysis notes' : 'Meal photos'} <ChevronDown size={16} /></summary>
            <MealPhotos photos={photos} vision={vision.data} disabled={!!busy} active={active}
              fallback={fallback} setFallback={setFallback}
              choose={choose} remove={removePhoto} analyze={analyze} />
          </details>
          {vision.isError && <p role="alert">{message(vision.error)}</p>}
          {busy === 'analysis' && <p role="status">Identifying foods and matching nutrition…</p>}
          {photos.length > 1 && <small>Keep each portion once, even if photographed twice.</small>}
          {!!unmatched.length && vision.data && !busy && !repeat && (
            <div className="meal-notice">
              <strong>{unmatched.length} without a nutrition match</strong>
              <p>Retry USDA and send remaining food names to {vision.data.provider} for AI estimates, or edit below.</p>
              <button className="meal-secondary" onClick={() => void rematch(unmatched, true)}>
                Estimate unmatched foods
              </button>
            </div>
          )}
          {dishes.map((dish) => {
            const index = photos.findIndex((p) => p.id === dish.rows[0].photoId)
            return <DishReview key={dish.key} dish={dish} photo={photos[index]} photoNumber={index + 1}
              prompts={prompts} vision={vision.data} change={(next) => replaceRows(dish.rows, next)}
              answer={(row, choice) => {
                if ((row.answer || row.suggestion?.food) === (choice || row.suggestion?.food)) {
                  replaceRows([row], [{ ...row, answer: choice }])
                } else void rematch([row], fallback, choice)
              }} />
          })}
          {rows.some((r) => !r.suggestion?.detail) && (
            <small>USDA receives food names for search and IDs for preview, never photos or grams.</small>
          )}
          {rows.map((row, index) => !row.suggestion?.detail && (
            <FoodReview
              key={row.id}
              position={index + 1}
              photoNumber={photos.findIndex((p) => p.id === row.photoId) + 1}
              repeatOf={possibleRepeat(rows, index) + 1}
              row={row}
              vision={vision.data}
              remove={() => setRows((current) => current.filter((r) => r.id !== row.id))}
              update={(item) =>
                setRows((current) => current.map((r) => (r.id === row.id ? { ...r, item } : r)))
              }
            />
          ))}
          <button
            className="mt-3 w-full"
            onClick={() => {
              setError('')
              setRows((current) => [...current, { id: crypto.randomUUID() }])
            }}
            disabled={rows.length >= 100}
          >
            <Plus size={17} />
            {reviewing ? 'Add food' : 'Search food without a photo'}
          </button>
          {items.some((i) => i.nutrition_source === 'ai_estimated') && (
            <p className="meal-notice">Saving confirms unverified AI estimates. Expand foods to review assumptions.</p>
          )}
          {items.length > 0 && items.length < rows.length && !repeat && <p>Subtotal for reviewed foods only</p>}
          {items.length > 0 && !repeat && (dishes.length !== 1 || dishes[0].rows.length !== rows.length || items.length !== rows.length) && (
            <div className="meal-totals" aria-live="polite">
              {metrics.map((metric, index) => (
                <div key={metric}>
                  <small>{['Energy', 'Protein', 'Carbs', 'Fat'][index]}</small>
                  <strong>
                    {number(amount(items, metric), index ? 1 : 0)} {index ? 'g' : 'kcal'}
                  </strong>
                </div>
              ))}
            </div>
          )}
          {reviewing && !ready && (
            <p role="status">{photos.some((p) => !p.estimate) ? 'Analyze or remove pending photos before saving.'
              : rows.length > 100 ? 'Keep up to 100 foods in a meal.'
              : repeat ? 'Check possible duplicate portions before saving.'
              : 'Complete or remove the remaining foods before saving.'}</p>
          )}
        </fieldset>
        {error && (
          <p className="meal-error" role="alert">
            {error}
          </p>
        )}
        {reviewing && (
          <div className="meal-actions">
            <button onClick={cancel} disabled={!!busy}>
              Cancel
            </button>
            <button className="primary" onClick={save} disabled={!ready || !zone || !when || !!busy}>
              {busy === 'save' ? 'Saving…' : 'Confirm & save meal'}
            </button>
          </div>
        )}
      </div>
    </dialog>
  )
}

export function MealLogger() {
  const [open, setOpen] = useState(false)
  const [receipt, setReceipt] = useState<Receipt>()
  const cache = useQueryClient()
  const recent = useQuery({
    queryKey: ['meals', 'personal'],
    queryFn: ({ signal }) => mealRequest<Receipt[]>('?limit=5', { signal }),
  })
  return (
    <section className="meal-entry my-5">
      <div className="split">
        <div className="flex items-center gap-3">
          <span className="symbol">
            <Utensils size={18} />
          </span>
          <h2>Meals</h2>
        </div>
        <button
          className="primary"
          onClick={() => {
            setReceipt(undefined)
            setOpen(true)
          }}
        >
          <Plus size={17} /> Log meal
        </button>
      </div>
      {receipt && (
        <p role="status" className="meal-success">
          <CheckCircle2 size={16} /> Saved {receipt.meal_type} · {dateLabel(receipt.local_date, true)} ·{' '}
          {number(receipt.totals.energy_kcal === null ? null : Number(receipt.totals.energy_kcal))} kcal
        </p>
      )}
      {recent.isError && <button onClick={() => recent.refetch()}>Retry recent meals</button>}
      {!!recent.data?.length && (
        <details>
          <summary>
            Recent meals <ChevronDown size={16} />
          </summary>
          {recent.data.map((r) => (
            <div key={r.id} className="split meal-summary">
              <div>
                <strong className="capitalize">{r.meal_type}</strong> · {dateLabel(r.local_date, true)} ·{' '}
                {new Date(r.consumed_at).toLocaleTimeString('en-US', {
                  timeZone: r.zone,
                  hour: 'numeric',
                  minute: '2-digit',
                })}
                <p>
                  {r.items
                    .map((i) => {
                      const source = i.nutrition_source === 'ai_estimated' ? 'AI estimate'
                        : i.nutrition_source === 'usda' ? 'USDA' : 'Manual'
                      return i.food_name + ' (' + Number(i.confirmed_weight_g) + ' g, ' + source + ')'
                    })
                    .join(', ')}
                </p>
              </div>
              <strong>
                {number(r.totals.energy_kcal === null ? null : Number(r.totals.energy_kcal))} kcal
              </strong>
            </div>
          ))}
        </details>
      )}
      {recent.data?.[0] && (
        <MealDayReview key={receipt?.id ?? 'recent'} initial={receipt?.local_date ?? recent.data[0].local_date} />
      )}
      <p>Charts sum logged meals. Whole-day totals override individual nutrients. A logged day may be incomplete.</p>
      {open && (
        <MealDialog
          close={() => setOpen(false)}
          saved={(r) => {
            setReceipt(r)
            setOpen(false)
            void cache.invalidateQueries({
              predicate: (query) => query.queryKey[1] === 'personal',
            })
          }}
        />
      )}
    </section>
  )
}
