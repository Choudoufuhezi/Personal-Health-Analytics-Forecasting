import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { dateLabel, number, read, type Dataset, type Row, type Reading } from './health'
import { band, convert, type Preview, type Scale } from './projection'
import './forecast.css'

export default function Forecast({ rows, dataset, custom = false }: { rows: Row[]; dataset: Dataset; custom?: boolean }) {
  const [scale, setScale] = useState<Scale>('Weight')
  const [model, setModel] = useState('ridge')
  const demo = dataset === 'demo'
  const end = demo || custom ? rows.at(-1)?.date : undefined
  const result = useQuery({
    queryKey: ['weight-preview', dataset, end, model],
    queryFn: ({ signal }) => read<Preview>('analytics/weight-preview', dataset, signal, end ? { end, model } : { model }),
  })
  const preview = result.data
  const latest = rows.slice().reverse().find((r) => r.weight_kg !== null)
  const base = preview?.baseline_kg ?? latest?.weight_kg ?? null
  const date = preview?.baseline_date ?? latest?.date
  const unit = scale === 'Change %' ? '%' : 'kg'
  const value = (kg: Reading) => convert(kg, base, scale)
  const display = (n: Reading) => n === null ? '—' : number(n, 2, scale !== 'Weight') + ' ' + unit
  const points = preview?.points ?? []
  const available = points.filter((p) => p.predicted_kg !== null)
  const last = available.at(-1)
  const anchorOutsideRange = !!date && (!rows.length || date < rows[0].date)
  const chart = [
    ...(last && date && anchorOutsideRange ? [{ time: Date.parse(date), forecast: value(base) }] : []),
    ...rows.map((r) => ({
      time: Date.parse(r.date), actual: value(r.weight_kg), trend: value(r.weight_ma_7d),
      forecast: last && r.date === date ? value(base) : null,
    })),
    ...available.map((p) => ({
      time: Date.parse(p.target_date), forecast: value(p.predicted_kg), interval: band(p, base, scale),
    })),
  ]
  if (result.isPending) return <section role="status">Calculating projections…</section>
  if (result.isError) return <section><button onClick={() => result.refetch()}>Retry forecast</button></section>
  const counts = (
    <div className="horizons">
      {points.map((p) => <div key={p.horizon_days}>
        <small>{p.horizon_days}D · {dateLabel(p.target_date)}</small>
        <strong>{display(value(p.predicted_kg))}</strong>
        <small>{p.pairs} training pairs{p.missing_pairs > 0 ? ' · ' + p.missing_pairs + ' more needed' : ''}</small>
      </div>)}
    </div>
  )
  if (!date || !base) return <section className="forecast">
    <h2>Body weight trajectory</h2>
    <p>{points[0]?.reason} Forecast origin {dateLabel(result.data.origin, true)}.</p>
    {counts}
    <p>Each horizon needs 60 historical pairs of eligible inputs and measured outcomes.</p>
  </section>
  return (
    <section className="forecast">
      <div className="split flex-wrap gap-3">
        <div>
          <h2>Body weight trajectory</h2>
          <p>Baseline {number(base, 2)} kg measured {dateLabel(date, true)}</p>
        </div>
        <div className="seg" role="group" aria-label="Weight scale">
          {(['Weight', 'Change', 'Change %'] as const).map((s) =>
            <button key={s} aria-pressed={s === scale} onClick={() => setScale(s)}>{s}</button>)}
        </div>
      </div>
      <div className="split flex-wrap gap-3 my-4">
        <div>
          {last ? <>
            <small>{last.horizon_days}-day projection · {dateLabel(last.target_date, true)}</small>
            <div className="forecast-value">{display(value(last.predicted_kg))}</div>
            <p>{number(last.change_kg, 2, true)} kg · {number(convert(last.predicted_kg, base, 'Change %'), 2, true)}% from baseline</p>
          </> : <p>{points[0]?.reason}</p>}
        </div>
        <div className="seg" role="group" aria-label="Regression model">
          {['ridge', 'ols'].map((m) => <button key={m} aria-pressed={model === m}
            onClick={() => setModel(m)}>{m === 'ols' ? 'OLS' : 'Ridge'}</button>)}
        </div>
      </div>
      <div className="legend flex-wrap gap-4">
        <span><i className="dot" />Measured</span>
        <span><i className="history-line" />7-day average</span>
        {last && <span><i className="future-line" />Forecast</span>}
      </div>
      <div className="plot">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <ComposedChart data={chart} margin={{ top: 15, right: 24 }}>
            <CartesianGrid vertical={false} stroke="var(--rule)" strokeDasharray="4 4" />
            <XAxis type="number" dataKey="time" domain={['dataMin','dataMax']}
              tickFormatter={(t) => dateLabel(new Date(t).toISOString().slice(0,10))}
              minTickGap={32} tickMargin={8} axisLine={false} tickLine={false} stroke="var(--secondary)" />
            <YAxis domain={['auto','auto']} width={52} tickLine={false} axisLine={false}
              stroke="var(--secondary)" tickFormatter={(n) => String(+n.toFixed(2))} />
            <Tooltip labelFormatter={(t) => Number.isFinite(Number(t)) ? dateLabel(new Date(Number(t)).toISOString().slice(0,10), true) : ''}
              contentStyle={{ background: 'var(--surface)', borderRadius: 12, borderColor: 'var(--rule)' }}
              formatter={(v, name) => [Array.isArray(v) ? v.map(Number).map(display).join(' – ') : display(Number(v)), name]} />
            {preview && last && <ReferenceLine x={Date.parse(preview.origin)} stroke="var(--secondary)" strokeDasharray="3 4" />}
            {scale !== 'Weight' && <ReferenceLine y={0} stroke="var(--rule)" />}
            <Area dataKey="interval" name="Error range" stroke="none" fill="var(--estimate)" fillOpacity={0.16} isAnimationActive={false}/>
            <Line dataKey="trend" name="7-day average" stroke="var(--trend)" strokeWidth={2.5} dot={false} isAnimationActive={false}/>
            <Line dataKey="actual" name="Measured" stroke="var(--point)" strokeWidth={0}
              dot={{ r: 2.5, fill: 'var(--point)' }} isAnimationActive={false} />
            <Line dataKey="forecast" name="Forecast" stroke="var(--estimate)" strokeDasharray="6 5"
              strokeWidth={2.5} dot={{ r: 4, strokeDasharray: '0', fill: 'var(--surface)' }} connectNulls isAnimationActive={false}/>
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {preview && <>
        {counts}
        {!demo && !custom && preview.save_key &&
          <SaveForecast key={preview.save_key} saveKey={preview.save_key} model={model}
            refresh={() => result.refetch()} />}
        <p>{demo ? 'Demo' : 'Personal · Experimental'} · Forecast origin {dateLabel(preview.origin, true)}. Training uses completed days before the origin.
          Dashed lines connect estimates and do not represent daily predictions.</p>
        {available.some((p) => p.radius_kg !== null) && <p>Shading shows the 90th percentile of past absolute errors where at least 30 forecasts could be checked. Future coverage may differ.</p>}
      </>}
    </section>
  )
}

function SaveForecast({ saveKey, model, refresh }: {
  saveKey: string
  model: string
  refresh: () => void
}) {
  const save = useMutation({
    mutationFn: async () => {
      const response = await fetch('/api/v1/analytics/weight-forecasts?dataset=personal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, save_key: saveKey }),
      })
      if (response.status === 409) return 'stale'
      if (!response.ok) throw new Error('Save failed')
      return 'saved'
    },
  })
  if (save.data === 'stale') return <div role="status">
    This forecast has changed. <button onClick={refresh}>Refresh forecast</button>
  </div>
  return <div className="flex flex-wrap items-center gap-3 my-4">
    <button className="primary" disabled={save.isPending || save.isSuccess} onClick={() => save.mutate()}>
      {save.isPending ? 'Saving...' : save.isSuccess ? 'Forecast saved' : 'Save forecast'}
    </button>
    <small role="status">{save.isError ? 'Could not save. Check your sign-in and retry.'
      : save.isSuccess ? 'Saved to Personal for later comparison.'
      : 'Keep the available predictions and their inputs for later comparison.'}</small>
  </div>
}
