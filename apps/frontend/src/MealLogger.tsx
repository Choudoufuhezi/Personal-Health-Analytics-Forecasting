import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, CheckCircle2, ChevronDown, ImagePlus, Plus, Utensils, X } from 'lucide-react'
import { dateLabel, number, read } from './health'
import { MealDayReview } from './MealDayReview'
import { FoodReview, type FoodRow } from './FoodReview'
import {
  amount,
  gramsValid,
  localTime,
  mealRequest,
  message,
  metrics,
  photoProblem,
  post,
  type Estimate,
  type Receipt,
  type Vision,
} from './meals'
import './meals.css'

function MealDialog({ close, saved }: { close: () => void; saved: (receipt: Receipt) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const camera = useRef<HTMLInputElement>(null)
  const [photo, setPhoto] = useState<File>()
  const [preview, setPreview] = useState('')
  const [estimate, setEstimate] = useState<Estimate>()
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
    if (!photo) {
      setPreview('')
      return
    }
    const url = URL.createObjectURL(photo)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [photo])

  useEffect(() => {
    if (error) dialog.current?.querySelector('.meal-error')?.scrollIntoView({ block: 'nearest' })
  }, [error])

  function cancel() {
    if (busy === 'save') return
    if (photo || rows.length || estimate) setDiscard(true)
    else close()
  }

  function choose(file?: File) {
    if (!file) return
    const issue = photoProblem(file)
    setError(issue)
    setPhoto(issue ? undefined : file)
  }

  async function analyze() {
    if (!photo || !vision.data) return
    setBusy('analysis')
    setError('')
    const request = new AbortController()
    controller.current = request
    try {
      const result = await mealRequest<Estimate>('/analyze?consent=vision', {
        method: 'POST',
        body: photo,
        headers: { 'Content-Type': photo.type },
        signal: request.signal,
      })
      setEstimate(result)
      setRows(
        result.analysis.items.map((suggestion, index) => ({
          id: crypto.randomUUID(),
          suggestion,
          index,
        })),
      )
    } catch (e) {
      if (!request.signal.aborted) setError(message(e))
    } finally {
      setBusy(undefined)
    }
  }

  const items = rows.flatMap((row) => (row.item ? [row.item] : []))
  const ready =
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
        post({ consumed_at: when, zone, meal_type: type, items, estimation: estimate }, key),
      )
      saved(receipt)
    } catch (e) {
      setError(message(e))
      setBusy(undefined)
    }
  }
  const reviewing = !!estimate || rows.length > 0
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
          {profile.isError && (
            <div role="alert">
              Could not load your time zone. <button onClick={() => profile.refetch()}>Retry</button>
            </div>
          )}
          {!reviewing && (
            <>
              <input
                hidden
                ref={input}
                type="file"
                accept="image/jpeg,image/png"
                onChange={(e) => {
                  choose(e.target.files?.[0])
                  e.target.value = ''
                }}
              />
              <input
                hidden
                ref={camera}
                type="file"
                accept="image/jpeg,image/png"
                capture="environment"
                onChange={(e) => {
                  choose(e.target.files?.[0])
                  e.target.value = ''
                }}
              />
              <div
                className="photo-select"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault()
                  if (!busy) choose(e.dataTransfer.files[0])
                }}
              >
                {preview ? (
                  <img
                    src={preview}
                    alt="Meal preview"
                    onError={() => {
                      setError('Could not open this photo. Choose another.')
                      setPhoto(undefined)
                    }}
                  />
                ) : (
                  <>
                    <ImagePlus size={32} />
                    <strong>Add a meal photo</strong>
                    <small>JPEG or PNG · Up to 10 MB</small>
                  </>
                )}
                <div className="flex gap-2 flex-wrap justify-center">
                  <button className="meal-secondary" onClick={() => input.current?.click()}>
                    {photo ? 'Change photo' : 'Choose photo'}
                  </button>
                  {photo ? (
                    <button
                      onClick={() => {
                        setPhoto(undefined)
                        setError('')
                      }}
                    >
                      Remove photo
                    </button>
                  ) : (
                    <button className="take-photo" onClick={() => camera.current?.click()}>
                      <Camera size={17} /> Take photo
                    </button>
                  )}
                </div>
              </div>
              {vision.isError && <p role="alert">{message(vision.error)}</p>}
              {photo && vision.data && (
                <>
                  <p>
                    Analyze sends this photo without metadata to {vision.data.provider} at{' '}
                    {vision.data.destination} ({vision.data.model}). Visible details are shared. Charges
                    may apply.
                  </p>
                  <button className="primary w-full mt-3" onClick={analyze} disabled={!preview}>
                    {busy === 'analysis' ? 'Analyzing photo…' : 'Analyze photo'}
                  </button>
                </>
              )}
              {photo && vision.isPending && <p role="status">Checking photo service…</p>}
            </>
          )}
          {estimate && (
            <>
              <div className="meal-result">
                {preview && <img src={preview} alt="Meal being reviewed" />}
                <div>
                  <strong>
                    {estimate.analysis.items.length ? 'Check foods and portions' : 'No foods detected'}
                  </strong>
                  <p>
                    {estimate.model} · {estimate.analysis.items.length} suggestions
                  </p>
                </div>
              </div>
              {estimate.analysis.uncertainties.map((note, i) => (
                <p key={i}>• {note}</p>
              ))}
            </>
          )}
          {reviewing && (
            <p className="meal-notice">
              Search sends food names to USDA. Preview sends the selected food ID. Your photo and grams
              stay out of USDA requests.
            </p>
          )}
          {rows.map((row, index) => (
            <FoodReview
              key={row.id}
              position={index + 1}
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
            <p className="meal-notice">Totals include unverified AI nutrition estimates.</p>
          )}
          {items.length > 0 && items.length < rows.length && <p>Subtotal for reviewed foods only</p>}
          {items.length > 0 && (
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
            <p role="status">Preview each portion or remove unwanted foods before saving.</p>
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
