import { CheckCircle2, ChevronDown, CircleDashed, Info } from 'lucide-react'
import { dateLabel, number, type Coverage, type Row } from './health'
import { useQuery } from '@tanstack/react-query'
import { read, type Dataset } from './health'
import { assessWeight, dayOffset } from './readiness'
import './quality.css'

const names: Record<string, string> = {
  weight: 'Body weight',
  intake: 'Intake',
  energy: 'Expenditure',
  balance: 'Energy balance',
  steps: 'Steps',
  sleep: 'Sleep',
  activity: 'Activity record',
  carbohydrate: 'Carbohydrates',
  protein: 'Protein',
  fat: 'Fat',
}

function days(n: number) {
  return n + (n === 1 ? ' day' : ' days')
}

function IntervalBar({ metric, start }: { metric: Coverage; start: string }) {
  return (
    <svg
      className="interval-bar"
      aria-hidden="true"
      viewBox={'0 0 ' + metric.expected_days + ' 1'}
      preserveAspectRatio="none"
    >
      <rect width={metric.expected_days} height="1" fill="var(--trend)" />
      {metric.gaps.map((gap) => (
        <rect
          key={gap.start}
          x={dayOffset(start, gap.start)}
          width={gap.days}
          height="1"
          fill="var(--rule)"
        />
      ))}
      {metric.expected_days <= 90 &&
        Array.from({ length: metric.expected_days - 1 }, (_, i) => (
          <line
            key={i}
            x1={i + 1}
            x2={i + 1}
            y2={1}
            stroke="var(--surface)"
            strokeWidth={1}
            vectorEffect="non-scaling-stroke"
          />
        ))}
    </svg>
  )
}

function MetricCoverage({ metric, start }: { metric: Coverage; start: string }) {
  const { observed_days, expected_days, coverage_pct, last_observed, longest_gap_days, gaps } = metric
  return (
    <details className="quality">
      <summary>
        <span className="quality-name">{names[metric.metric] ?? metric.metric}</span>
        <span className="quality-count">
          {observed_days}/{expected_days} days
        </span>
        <b>{number(coverage_pct, 1)}%</b>
        <ChevronDown size={16} aria-hidden="true" />
        <IntervalBar metric={metric} start={start} />
        <span className="quality-meta">
          <span>Last recorded {last_observed ? dateLabel(last_observed, true) : '—'}</span>
          <span>{longest_gap_days ? 'Longest gap · ' + days(longest_gap_days) : 'No gaps'}</span>
        </span>
      </summary>
      <div className="gap-list">
        {gaps.length ? (
          <>
            <b>{days(metric.missing_days)} missing</b>
            <ul>
              {gaps.map((gap) => (
                <li className="split" key={gap.start}>
                  <span>
                    {dateLabel(gap.start, true)}
                    {gap.start !== gap.end && ' – ' + dateLabel(gap.end, true)}
                  </span>
                  <span>{days(gap.days)}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          'Recorded on every day in this range.'
        )}
      </div>
    </details>
  )
}

function Readiness({ rows, dataset }: { rows: Row[]; dataset: Dataset }) {
  const start = rows[0].date
  const end = rows.at(-1)!.date
  const candidates = useQuery({
    queryKey: ['forecast-features', dataset, start, end],
    queryFn: ({ signal }) =>
      read<{ regression_eligible: boolean }[]>('analytics/forecast-features', dataset, signal, { start, end }),
  })
  const { checks, pairedDays, completeDays } = assessWeight(rows)
  return (
    <section className="readiness">
      <h2>Weight forecast readiness</h2>
      <p>
        Provisional sample requirements for this range. Meeting a minimum does not establish forecast
        accuracy.
      </p>
      {checks.map(({ model, basis, count, minimum, met, stale }) => (
        <div key={model} className="model-check">
          <div className="split">
            <b>{model}</b>
            <span className={met ? 'minimum-met' : 'minimum-short'}>
              {met ? <CheckCircle2 size={15} /> : <CircleDashed size={15} />}
              {met ? 'Minimum met' : stale && count >= minimum ? 'Needs recent weight' : days(minimum - count) + ' short'}
            </span>
          </div>
          <small>
            {basis} · {count} recorded, {minimum} required
          </small>
        </div>
      ))}
      <h3>Same-day records</h3>
      <div className="split">
        <span>Weight, complete intake and expenditure</span>
        <b>
          {pairedDays}/{rows.length}
        </b>
      </div>
      <div className="split">
        <span>All three plus steps and sleep</span>
        <b>
          {completeDays}/{rows.length}
        </b>
      </div>
      {candidates.data && (
        <p>
          {candidates.data.filter((day) => day.regression_eligible).length}/{rows.length} days with all five signals
          after optional estimates. Forecasts require 60 training pairs per horizon.
        </p>
      )}
      {candidates.isError && <button onClick={() => candidates.refetch()}>Retry estimates</button>}
    </section>
  )
}

function Notes({ metrics, end }: { metrics: Map<string, Coverage>; end: string }) {
  const weight = metrics.get('weight')
  const balance = metrics.get('balance')
  const intake = metrics.get('intake')
  const notes: string[] = []
  if (weight && !weight.last_observed)
    notes.push('No measured weight in this range. Estimated weights do not count.')
  else if (weight?.last_observed && weight.last_observed !== end)
    notes.push(
      'The last weight reading is ' +
        days(dayOffset(weight.last_observed, end)) +
        ' before the end of this range.',
    )
  if (balance?.missing_days)
    notes.push(
      'Balance is unavailable on ' +
        days(balance.missing_days) +
        '. Only past days with complete intake and recorded expenditure qualify.',
    )
  if (intake?.observed_days)
    notes.push('A single meal counts toward logged intake. Partial days are excluded from balance.')
  if (!notes.length) return null
  return (
    <section className="coverage-notes">
      <h2 className="flex items-center gap-2">
        <Info size={18} /> Data quality notes
      </h2>
      <ul>
        {notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </section>
  )
}

export function Quality({
  dataset,
  coverage,
  rows,
  hidden,
}: {
  dataset: Dataset
  coverage: Coverage[]
  rows: Row[]
  hidden: boolean
}) {
  const metrics = new Map(
    coverage.filter((c) => !hidden || c.metric !== 'weight').map((c) => [c.metric, c]),
  )
  const start = rows[0].date
  const end = rows.at(-1)!.date
  const ordered = [...Object.keys(names), ...metrics.keys()]
  return (
    <div className="coverage-layout">
      <section>
        <div className="split">
          <h2>Data completeness</h2>
          <div className="legend">
            <span>
              <i className="observed-key" />
              Recorded
            </span>
            <span>
              <i className="gap-key" />
              Missing
            </span>
          </div>
        </div>
        <p>{days(rows.length)} within recorded history. Select a metric to see missing dates.</p>
        <div className="split coverage-axis">
          <span>{dateLabel(start, true)}</span>
          <span>{dateLabel(end, true)}</span>
        </div>
        {[...new Set(ordered)].map((key) => {
          const metric = metrics.get(key)
          return metric && <MetricCoverage key={key + start + end} metric={metric} start={start} />
        })}
      </section>
      <aside>
        {!hidden && <Readiness dataset={dataset} rows={rows} />}
        <Notes metrics={metrics} end={end} />
      </aside>
    </div>
  )
}
