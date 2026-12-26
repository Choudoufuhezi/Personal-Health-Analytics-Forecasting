import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Bar, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { dateLabel, number, read, type Dataset, type Reading } from './health'
import { errorKg, issueTime, plotRows, statuses, type Observation, type Summary } from './accuracyData'
import { names } from './modelNames'
import './accuracy.css'

const kg = (n: Reading, signed = false) => n === null ? '—' : number(n, 2, signed) + ' kg'
const modelName = (model: string) => names[model] ?? model
const label = (model: string) => modelName(model) + (names[model] ? ' · v1' : '')

export default function Accuracy({ dataset }: { dataset: Dataset }) {
  const [horizon, setHorizon] = useState(7)
  const [source, setSource] = useState('scheduled')
  const [selected, setSelected] = useState('')
  const demo = dataset === 'demo'
  const result = useQuery({
    queryKey: ['accuracy', dataset, horizon, source],
    queryFn: ({ signal }) => read<Summary[]>('analytics/forecast-accuracy', dataset, signal, { horizon, source }),
    refetchInterval: demo ? false : 60000,
    refetchOnWindowFocus: !demo,
  })
  return (
    <div className="accuracy">
      <div className="toolbar">
        <div>
          <h1>Forecast accuracy</h1>
          <p>{demo ? 'Demo · Synthetic 2025 backtest' : 'Personal · Saved forecasts'} · All issue dates</p>
        </div>
        <div className="split">
          {!demo && <select value={source} aria-label="Forecast source" onChange={e => setSource(e.target.value)}>
            <option value="scheduled">Scheduled</option>
            <option value="manual">Manual saves</option>
          </select>}
          <div className="seg" role="group" aria-label="Forecast horizon">
            {[7, 14, 30, 90].map(h => <button key={h} aria-pressed={h === horizon}
              onClick={() => setHorizon(h)}>{h}D</button>)}
          </div>
        </div>
      </div>
      {result.isPending ? <section className="status" role="status">Loading forecast history…</section>
        : result.isError ? <section className="status" role="alert">Could not load forecast history.
          <button onClick={() => result.refetch()}>Retry</button></section>
        : !result.data.length ? <section className="status">
          <h2>No {source === 'manual' ? 'manual saves' : 'scheduled forecasts'} yet</h2>
          <p>{source === 'manual' ? 'Save an eligible forecast on the Trajectory tab to track it here.'
            : 'The daily check starts at 08:00 in your profile time zone. View its status on the Trajectory tab.'}</p>
        </section>
        : <Report key={source} models={result.data} days={horizon} manual={source === 'manual'}
            selected={selected} setSelected={setSelected} />}
    </div>
  )
}

export function Report({ models, days, manual, selected, setSelected }: {
  models: Summary[]
  days: number
  manual: boolean
  selected: string
  setSelected: (model: string) => void
}) {
  const current = models.find(m => m.model === selected)
    ?? models.reduce((a, b) => b.available.n > a.available.n ? b : a)
  const { available, history, intervals } = current
  const scored = available.n
  const next = history.filter(r => r.status === 'pending').at(-1)
  const missing = history.filter(r => r.status === 'missing_target').length
  const shared = current.matched.n
  const lowest = Math.min(...models.map(m => m.matched.mae_kg ?? Infinity))
  return (
    <div className="accuracy-report">
      <section>
        <div className="split">
          <div>
            <h2>{days}-day forecast error</h2>
            <p>Each prediction targets the date {days} days after it was issued.</p>
          </div>
          <select aria-label="Forecast model" value={current.model} onChange={e => setSelected(e.target.value)}>
            {models.map(m => <option value={m.model} key={m.model}>{label(m.model)}</option>)}
          </select>
        </div>
        <div className="score-grid">
          <div><small>Mean absolute error</small><strong>{kg(available.mae_kg)}</strong><small>MAE · Typical miss</small></div>
          <div><small>Root mean square error</small><strong>{kg(available.rmse_kg)}</strong><small>RMSE · Weights larger misses more</small></div>
          <div><small>Signed bias</small><strong>{kg(available.bias_kg, true)}</strong><small>Positive means overprediction</small></div>
          <div><small>Scored forecasts</small><strong>{scored}</strong><small>{missing} missing weights · {history.filter(r => r.status === 'pending').length} pending</small></div>
        </div>
        {scored > 0 ? <ComparisonPlot history={history} /> :
          <div className="empty-plot">
            <h2>No scored forecasts yet</h2>
            <p>{next ? 'Next target is ' + dateLabel(next.target, true) + '. Scoring starts after the target day closes.'
              : history.some(r => r.status === 'awaiting') ? 'The scheduler will check closed targets on its next cycle.'
              : missing ? 'No measured weight was available on the target dates. A later sync can fill these gaps.'
              : history[0]?.reason ?? 'This model needs more observations.'}</p>
          </div>}
        {intervals.length ? intervals.map(i => <p key={i.level}>
          {number(i.level * 100)}% interval coverage · {i.inside} of {i.total} outcomes inside the bounds ({number(i.inside / i.total * 100, 1)}%).
        </p>) : <p>Interval coverage is unavailable until scored predictions include bounds.</p>}
      </section>
      {!manual && <section>
        <h2>Model comparison</h2>
        <p>{shared ? 'Errors use only the ' + shared + ' forecasts per model with matching issue times, target dates and measurements. Lower MAE means a smaller average miss.'
          : 'No shared scores yet. Each model needs a measured outcome from the same forecast batch.'}</p>
        <div className="scroll" tabIndex={0} aria-label="Shared forecast errors">
          <table>
            <thead><tr><th>Model</th><th>All scored</th><th>Shared</th><th>MAE (kg)</th><th>RMSE (kg)</th><th>Bias (kg)</th></tr></thead>
            <tbody>{models.map(m => <tr key={m.model} className={m === current ? 'active-score' : ''}>
              <th scope="row"><button aria-pressed={m === current} onClick={() => setSelected(m.model)}>{label(m.model)}</button></th>
              <td>{m.available.n}</td><td>{m.matched.n}</td>
              <td>{number(m.matched.mae_kg, 2)}
                {m.matched.mae_kg === lowest && <small>Lowest MAE</small>}
              </td>
              <td>{number(m.matched.rmse_kg, 2)}</td><td>{number(m.matched.bias_kg, 2, true)}</td>
            </tr>)}</tbody>
          </table>
        </div>
      </section>}
      <History key={current.model + days} model={current.model} history={history} manual={manual} />
    </div>
  )
}

function ComparisonPlot({ history }: { history: Observation[] }) {
  const [errors, setErrors] = useState(false)
  const rows = plotRows(history)
  return <>
    <div className="split">
      <div className="legend">
        {errors ? <span><i className="in" />Prediction − measured (kg)</span> : <>
          <span><i className="line" />Measured (kg)</span>
          <span><i className="forecast-key" />Predicted (kg)</span>
        </>}
      </div>
      <div className="seg" role="group" aria-label="Chart measure">
        <button aria-pressed={!errors} onClick={() => setErrors(false)}>Weight</button>
        <button aria-pressed={errors} onClick={() => setErrors(true)}>Error</button>
      </div>
    </div>
    <div className="plot">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} margin={{ top: 8, right: 20, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--rule)" strokeDasharray="4 4" />
          <XAxis dataKey="target" tickFormatter={d => dateLabel(d)} tickLine={false} axisLine={false}
            stroke="var(--secondary)" minTickGap={24} />
          <YAxis width={48} domain={errors ? ['auto', 'auto'] : ['dataMin - 0.3', 'dataMax + 0.3']}
            tickFormatter={n => String(+n.toFixed(2))} stroke="var(--secondary)" axisLine={false} tickLine={false} />
          <Tooltip labelFormatter={d => d ? dateLabel(String(d), true) : ''}
            contentStyle={{ background: 'var(--surface)', borderColor: 'var(--rule)', borderRadius: 12 }}
            formatter={(v, name) => [kg(Number(v), errors), name]} />
          {errors && <ReferenceLine y={0} stroke="var(--secondary)" />}
          {errors && <Bar dataKey="error" name="Error" fill="var(--intake)" maxBarSize={24} isAnimationActive={false} />}
          {!errors && <Line dataKey="actual" name="Measured" stroke="var(--trend)" strokeWidth={2.5}
            dot={{ r: 2.5, fill: 'var(--trend)' }} isAnimationActive={false} />}
          {!errors && <Line dataKey="forecast" name="Predicted" stroke="var(--estimate)" strokeDasharray="5 4"
            strokeWidth={2} dot={{ r: 2.5, strokeDasharray: '0', fill: 'var(--surface)' }} isAnimationActive={false} />}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
    <small>Target dates · Last {rows.length} attempts through the latest score. Summary metrics use all scored forecasts.</small>
  </>
}

function History({ model, history, manual }: { model: string; history: Observation[]; manual: boolean }) {
  const [filter, setFilter] = useState('all')
  const [offset, setOffset] = useState(0)
  const rows = history.filter(r => filter === 'all' || (filter === 'shared' ? r.shared : r.status === filter))
  const pageSize = 10
  const start = offset < rows.length ? offset : 0
  const showBounds = history.some(r => r.lower_kg !== null)
  return <section>
    <div className="split">
      <h2>Forecast history · {modelName(model)}</h2>
      <select aria-label="Filter forecast history" value={filter} onChange={e => { setFilter(e.target.value); setOffset(0) }}>
        <option value="all">All attempts ({history.length})</option>
        {!manual && <option value="shared">Shared scores ({history.filter(r => r.shared).length})</option>}
        {Object.entries(statuses).map(([k, v]) =>
          <option key={k} value={k}>{v} ({history.filter(r => r.status === k).length})</option>)}
      </select>
    </div>
    <p>Weights in kg. Error is predicted minus measured. Only scored rows enter the metrics.</p>
    {!rows.length ? <p>No forecasts match this filter.</p> : <>
      <div className="scroll" tabIndex={0} aria-label="Forecast history">
        <table>
          <thead><tr><th>Target</th><th>Issued</th><th>Predicted</th><th>Measured</th><th>Error</th>
            {showBounds && <th>Interval</th>}<th>Status</th></tr></thead>
          <tbody>{rows.slice(start, start + pageSize).map((r, i) => <tr key={i}>
            <th scope="row">{dateLabel(r.target, true)}</th><td>{issueTime(r)}</td>
            <td>{number(r.predicted_kg, 2)}</td><td>{number(r.actual_kg, 2)}</td>
            <td>{number(errorKg(r), 2, true)}</td>
            {showBounds && <td>{r.lower_kg === null ? '—' : number(r.lower_kg, 2) + ' – ' + number(r.upper_kg, 2)}</td>}
            <td className="score-status">{statuses[r.status]}{r.reason && <small>{r.reason}</small>}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <div className="split mt-3">
        <button disabled={!start} onClick={() => setOffset(start - pageSize)}>Previous</button>
        <small>{start + 1}–{Math.min(start + pageSize, rows.length)} of {rows.length}</small>
        <button disabled={start + pageSize >= rows.length} onClick={() => setOffset(start + pageSize)}>Next</button>
      </div>
    </>}
  </section>
}
