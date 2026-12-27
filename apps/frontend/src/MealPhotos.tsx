import { useEffect, useRef, useState } from 'react'
import { Camera, ImagePlus, X } from 'lucide-react'
import { photoLimit, type MealPhoto } from './mealSession'
import type { Vision } from './meals'

export function Thumbnail({ file, label }: { file: File; label: string }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    const src = URL.createObjectURL(file)
    setUrl(src)
    return () => URL.revokeObjectURL(src)
  }, [file])
  return url ? <img src={url} alt={label} /> : null
}

type Props = {
  fallback: boolean
  setFallback: (value: boolean) => void
  photos: MealPhoto[]
  vision?: Vision
  active?: string
  disabled: boolean
  choose: (files: File[]) => void
  analyze: (pending: MealPhoto[]) => void
  remove: (id: string) => void
}

export function MealPhotos({ fallback, setFallback, photos, vision, active, disabled, choose, analyze, remove }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const camera = useRef<HTMLInputElement>(null)
  const pending = photos.filter((p) => !p.estimate)
  const full = photos.length >= photoLimit
  function pick(element: HTMLInputElement) {
    choose(Array.from(element.files ?? []))
    element.value = ''
  }
  return (
    <>
      <input hidden ref={input} type="file" multiple accept="image/jpeg,image/png"
        onChange={(e) => pick(e.target)} />
      <input hidden ref={camera} type="file" capture="environment" accept="image/jpeg,image/png"
        onChange={(e) => pick(e.target)} />
      <div className="photo-select" onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          if (!disabled) choose(Array.from(e.dataTransfer.files))
        }}>
        <strong>Selected · {photos.length} / {photoLimit}</strong>
        {!!photos.length && (
          <div className="meal-thumbnails">
            {photos.map((p, i) => (
              <div key={p.id}>
                <Thumbnail file={p.file} label={'Photo ' + (i + 1)} />
                <button aria-label={'Remove photo ' + (i + 1)} onClick={() => remove(p.id)}>
                  <X size={15} />
                </button>
                <small>#{i + 1} · {active === p.id ? 'Analyzing' : p.estimate
                  ? p.estimate.analysis.items.length + ' found' : p.error ? 'Failed' : 'Ready'}</small>
              </div>
            ))}
          </div>
        )}
        {!full && (
          <div className="flex gap-2 flex-wrap justify-center">
            <button className="meal-secondary" onClick={() => input.current?.click()}>
              <ImagePlus size={17} /> {photos.length ? 'Add photos' : 'Choose photos'}
            </button>
            <button className="take-photo" onClick={() => camera.current?.click()}>
              <Camera size={17} /> Take photo
            </button>
          </div>
        )}
        <small>JPEG or PNG · Up to 10 MB each · Draft lasts until you close or reload</small>
      </div>
      {photos.map((p, i) => (
        <div key={p.id}>
          {p.error && <p role="alert">Photo {i + 1} · {p.error}{' '}
            <button onClick={() => analyze([p])}>Retry photo {i + 1}</button></p>}
          {p.estimate && !p.estimate.analysis.items.length && <p>Photo {i + 1} · No foods detected.</p>}
          {p.estimate?.analysis.uncertainties.map((note, n) => <p key={n}>Photo {i + 1} · {note}</p>)}
        </div>
      ))}
      {!!pending.length && vision && (
        <>
          <p>Only pending photos go to {vision.provider} at {vision.destination} ({vision.model}).
            Metadata is removed. Visible details are shared. Matching sends food names and IDs to USDA
            and may send candidate descriptions to {vision.provider}. Charges may apply.</p>
          <label className="meal-opt-in">
            <input type="checkbox" checked={fallback} onChange={(e) => setFallback(e.target.checked)} />
            Estimate missing nutrition with {vision.provider} for this meal
          </label>
          <button className="primary w-full mt-3" onClick={() => analyze(pending)}>
            {active ? 'Analyzing photo ' + (photos.findIndex((p) => p.id === active) + 1)
              : 'Analyze ' + pending.length + (pending.length === 1 ? ' photo' : ' photos')}
          </button>
        </>
      )}
    </>
  )
}
