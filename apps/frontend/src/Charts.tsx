import { useEffect, useRef, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Activity,
  ArrowDownLeft,
  ArrowUpRight,
  Footprints,
  Moon,
  Scale,
} from 'lucide-react'
import {
  Area,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { average, dateLabel, nextWeightReference, number, type Metric, type Row } from './health'

type Rows = { rows: Row[] }
const energyViews = ['Daily', '7-day average', 'Balance'] as const
type EnergyView = (typeof energyViews)[number]

function Plot({
  rows,
  mode,
  select,
  rangeMean,
  view = 'Daily',
}: Rows & {
  select?: (i: number) => void
  mode: 'weight' | 'energy' | 'steps' | 'sleep'
  rangeMean?: number
  view?: EnergyView
}) {
  const energy = mode === 'energy'
  const balance = view === 'Balance'
  const rolling = view === '7-day average'
  const weight = mode === 'weight'
  const last = rows.at(-1)!
  const next = weight ? nextWeightReference(last) : null
  const compact = !energy && !weight
  const color = mode === 'sleep' ? 'var(--sleep)' : 'var(--trend)'
  const key = mode === 'sleep' ? 'sleep_hours' : 'steps'
  const gradient = 'wash-' + mode

  return (
    <div className={compact ? 'plot compact' : 'plot'}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <ComposedChart
          data={next ? [...rows, next] : rows}
          onClick={(state) => {
            if (state.activeTooltipIndex != null) select?.(Number(state.activeTooltipIndex))
          }}
          margin={{ top: 12, right: next ? 24 : 16, left: 0, bottom: 0 }}
          barGap={2}
        >
          <defs>
            <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={0.22} />
              <stop offset="100%" stopColor={color} stopOpacity={0.01} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--rule)" strokeDasharray="4 4" />
          <XAxis
            dataKey="date"
            tickFormatter={dateLabelForAxis}
            minTickGap={25}
            tickMargin={10}
            tickLine={false}
            axisLine={false}
            stroke="var(--secondary)"
          />
          <YAxis
            width={46}
            tickLine={false}
            axisLine={false}
            stroke="var(--secondary)"
            tickCount={5}
            domain={weight || balance || (energy && rolling) ? ['auto', 'auto'] : [0, 'auto']}
          />
          <Tooltip
            cursor={
              energy ? { fill: 'var(--tint)' } : { stroke: 'var(--point)', strokeDasharray: '4 4' }
            }
            filterNull={weight || rolling}
            labelFormatter={(value) => dateLabel(String(value), true)}
            contentStyle={{
              background: 'var(--surface)',
              border: '1px solid var(--rule)',
              borderRadius: 12,
            }}
            itemStyle={{ color: 'var(--ink)' }}
            formatter={(value, name) => [
              value == null ? '—' : number(Number(value), weight || mode === 'sleep' ? 2 : 0),
              name,
            ]}
          />
          {weight && (
            <Area
              name="7-day average (kg)"
              dataKey="weight_ma_7d"
              stroke={color}
              strokeWidth={3}
              fill={'url(#' + gradient + ')'}
              isAnimationActive={false}
              dot={rows.length === 1}
            />
          )}
          {weight && (
            <Line
              name="Weight (kg)"
              dataKey="weight_kg"
              stroke="var(--point)"
              strokeWidth={0}
              dot={{ r: rows.length > 45 ? 2 : 3.5, fill: 'var(--point)' }}
              isAnimationActive={false}
            />
          )}
          {next && (
            <ReferenceLine
              segment={[
                { x: last.date, y: next.reference },
                { x: next.date, y: next.reference },
              ]}
              stroke="var(--estimate)"
              strokeDasharray="5 4"
              strokeWidth={2}
            />
          )}
          {next && (
            <Line
              name="Prior 7-day average (kg)"
              dataKey="reference"
              stroke="var(--estimate)"
              dot={{ r: 5, strokeWidth: 2.5, fill: 'var(--surface)' }}
              isAnimationActive={false}
            />
          )}
          {energy && view === 'Daily' && (
            <Bar
              name="Intake (kcal)"
              dataKey="energy_intake_kcal"
              fill="var(--intake)"
              radius={[3, 3, 0, 0]}
              maxBarSize={24}
              isAnimationActive={false}
            />
          )}
          {energy && view === 'Daily' && (
            <Bar
              name="Expenditure (kcal)"
              dataKey="energy_expenditure_kcal"
              fill="var(--expenditure)"
              radius={[3, 3, 0, 0]}
              maxBarSize={24}
              isAnimationActive={false}
            />
          )}
          {energy &&
            rolling &&
            ['intake', 'expenditure'].map((metric) => (
              <Line
                key={metric}
                name={metric === 'intake' ? '7-day intake (kcal)' : '7-day expenditure (kcal)'}
                dataKey={metric + '_ma_7d'}
                stroke={'var(--' + metric + ')'}
                strokeWidth={2.5}
                dot={{ r: rows.length > 45 ? 1 : 2 }}
                isAnimationActive={false}
              />
            ))}
          {balance && <ReferenceLine y={0} stroke="var(--point)" />}
          {balance && (
            <Bar
              name="Daily balance (kcal)"
              dataKey="energy_balance_kcal"
              fill="var(--point)"
              fillOpacity={0.45}
              maxBarSize={24}
              isAnimationActive={false}
            />
          )}
          {(balance || (compact && rolling)) && (
            <Line
              dataKey={balance ? 'balance_ma_7d' : mode + '_ma_7d'}
              name={balance ? '7-day balance (kcal)' : '7-day average'}
              stroke="var(--ink)"
              strokeWidth={2.5}
              dot={{ r: rows.length > 45 ? 1 : 2 }}
              isAnimationActive={false}
            />
          )}
          {compact && (
            <Bar
              dataKey={key}
              name={mode === 'steps' ? 'Steps' : 'Sleep (h)'}
              fill={color}
              radius={[3, 3, 0, 0]}
              maxBarSize={26}
              isAnimationActive={false}
            >
              {rangeMean !== undefined &&
                rows.map((row) => {
                  const value = row[key]
                  const belowMean = value !== null && value < rangeMean
                  return <Cell key={row.date} fillOpacity={belowMean ? 0.5 : 1} />
                })}
            </Bar>
          )}
          {rangeMean !== undefined && (
            <ReferenceLine
              y={rangeMean}
              stroke="var(--ink)"
              strokeDasharray="6 4"
              strokeWidth={1.5}
              zIndex={500}
              pointerEvents="none"
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

function dateLabelForAxis(date: string) {
  return dateLabel(date)
}

function Weight({ rows }: Rows) {
  const first = rows[0].weight_ma_7d
  const last = rows.at(-1)!
  const mean = last.weight_ma_7d
  const count = average(rows, 'weight_kg').count
  return (
    <section>
      <div className="split">
        <h2>Body weight</h2>
        <div className="legend">
          <span>
            <i className="line" />
            7-day average
          </span>
          <span>
            <i className="dot" />
            Daily weight
          </span>
          {count >= 4 && mean !== null && (
            <span>
              <i className="reference" />
              Next-day reference
            </span>
          )}
        </div>
      </div>
      <div className="headline">
        <strong>{number(mean, 2)}</strong> kg
        {mean !== null && first !== null && rows.length > 1 && (
          <span className="change">
            {number(mean - first, 2, true)} kg since {dateLabel(rows[0].date)}
          </span>
        )}
      </div>
      <p>
        7-day average · {last.weight_observations_7d}/7 days recorded through{' '}
        <span className="whitespace-nowrap">{dateLabel(last.date)}</span>
      </p>
      {count >= 4 ? (
        <Plot rows={rows} mode="weight" />
      ) : (
        <p className="placeholder">{count} measured days in this range. Four are needed for a trend.</p>
      )}
    </section>
  )
}

const energyMetrics = [
  ['energy_intake_kcal', 'Logged intake', ArrowDownLeft, 'intake'],
  ['energy_expenditure_kcal', 'Expenditure', ArrowUpRight, 'expenditure'],
  ['energy_balance_kcal', 'Balance', Activity, 'ink'],
] as const

function EnergySummary({ rows }: Rows) {
  return (
    <section className="flex flex-col">
      <div className="split">
        <h2>Daily averages</h2>
        <small>kcal / day</small>
      </div>
      {energyMetrics.map(([key, label, Icon, color]) => {
        const { count, mean } = average(rows, key)
        return (
          <div className="metric" key={key}>
            <div className="flex items-center gap-3">
              <span className="symbol" style={{ color: 'var(--' + color + ')' }}>
                <Icon size={19} />
              </span>
              <div>
                {label}
                <small>
                  {count}/{rows.length} {key === 'energy_balance_kcal' ? 'complete days' : 'days'}
                </small>
              </div>
            </div>
            <strong>{number(mean, 0, key === 'energy_balance_kcal')}</strong>
          </div>
        )
      })}
      <p>Logged intake includes partial days. Balance requires complete intake and recorded expenditure on days that have ended.</p>
    </section>
  )
}

const macros = [
  ['protein_g', 'Protein', 'protein'],
  ['carbohydrate_g', 'Carbohydrates', 'carbs'],
  ['fat_g', 'Fat', 'fat'],
] as const

function Macros({ rows }: Rows) {
  const stats = macros.map(([key, label, color]) => ({ label, color, ...average(rows, key) }))
  const scale = Math.ceil(Math.max(300, ...stats.map((m) => m.mean ?? 0)) / 50) * 50
  return (
    <section>
      <h2>Macronutrients</h2>
      <p>Daily averages · shared scale of 0–{scale} g</p>
      {stats.map(({ label, color, mean, count }) => (
        <div className="macro" key={label}>
          <div className="split">
            <span>{label}</span>
            <b>{number(mean, 1)} g</b>
          </div>
          <div className="track">
            {mean !== null && (
              <div style={{ width: (mean / scale) * 100 + '%', background: 'var(--' + color + ')' }} />
            )}
          </div>
          <small>
            {count}/{rows.length} days
          </small>
        </div>
      ))}
    </section>
  )
}

function EnergyPlot({ rows }: Rows) {
  const [view, setView] = useState<EnergyView>('Daily')
  const [index, setIndex] = useState(rows.length - 1)
  const scroll = useRef<HTMLDivElement>(null)
  const day = rows[index] ?? rows.at(-1)!

  useEffect(() => {
    const container = scroll.current
    if (!container) return
    const center = 46 + ((index + 0.5) * (container.scrollWidth - 62)) / rows.length
    if (center < container.scrollLeft || center > container.scrollLeft + container.clientWidth) {
      container.scrollLeft = center - container.clientWidth / 2
    }
  }, [index, rows.length, view])

  return (
    <>
      <div className="split mt-3">
        <div className="seg" role="group" aria-label="Energy view">
          {energyViews.map((name) => (
            <button key={name} aria-pressed={view === name} onClick={() => setView(name)}>
              {name}
            </button>
          ))}
        </div>
        <div className="legend">
          {view === 'Balance' ? (
            <>
              <span>
                <i className="dot" />
                Daily net
              </span>
              <span>
                <i className="line" style={{ background: 'var(--ink)' }} />
                7-day net
              </span>
            </>
          ) : (
            <>
              <span>
                <i className="in" />
                Intake
              </span>
              <span>
                <i className="out" />
                Expenditure
              </span>
            </>
          )}
        </div>
      </div>
      {view === 'Balance' && !rows.some((row) => row.balance_observations_7d > 0) ? (
        <p className="placeholder">No eligible balance yet. Mark a past day complete after logging all meals and check that expenditure is recorded.</p>
      ) : (
        <>
          <div
            ref={scroll}
            className="energy-scroll"
            tabIndex={0}
            role="region"
            aria-label={view + ' energy chart'}
          >
            <div style={{ minWidth: view === 'Daily' ? 62 + 11 * rows.length : 0 }}>
              <Plot rows={rows} mode="energy" view={view} select={setIndex} />
            </div>
          </div>
          <div className="inspect">
            <button aria-label="Previous day" disabled={index === 0} onClick={() => setIndex(index - 1)}>
              <ChevronLeft size={18} />
            </button>
            <output>
              {dateLabel(day.date)} &middot;{' '}
              {view === 'Daily' ? (
                <>
                  In {number(day.energy_intake_kcal)} &middot; Out {number(day.energy_expenditure_kcal)}{' '}
                  &middot; Net {number(day.energy_balance_kcal, 0, true)} kcal
                </>
              ) : view === 'Balance' ? (
                <>
                  Net {number(day.energy_balance_kcal, 0, true)} &middot; 7-day avg{' '}
                  {number(day.balance_ma_7d, 0, true)} kcal ({day.balance_observations_7d}/7 complete days)
                </>
              ) : (
                <>
                  In {number(day.intake_ma_7d)} ({day.intake_observations_7d}/7) &middot; Out{' '}
                  {number(day.expenditure_ma_7d)} ({day.expenditure_observations_7d}/7) kcal/day
                </>
              )}
            </output>
            <button
              aria-label="Next day"
              disabled={index === rows.length - 1}
              onClick={() => setIndex(index + 1)}
            >
              <ChevronRight size={18} />
            </button>
          </div>
        </>
      )}
    </>
  )
}

function Context({ rows, sleep }: Rows & { sleep: boolean }) {
  const [rolling, setRolling] = useState(false)
  const last = rows.at(-1)!
  const metric = sleep ? 'sleep' : 'steps'
  const key: Metric = sleep ? 'sleep_hours' : 'steps'
  const { mean, count } = average(rows, key)
  const active = average(rows, 'active_minutes')
  return (
    <section>
      <div className="split">
        <h2>{sleep ? 'Sleep' : 'Physical activity'}</h2>
        <div className="legend">
          {mean !== null && (
            <button aria-pressed={rolling} onClick={() => setRolling(!rolling)}>
              7-day trend
            </button>
          )}
          {mean !== null && !rolling && (
            <span>
              <svg width="26" height="4" aria-hidden="true">
                <path d="M0 2H26" stroke="var(--ink)" strokeDasharray="6 4" strokeWidth={1.5} />
              </svg>
              {rows.length}-day average
            </span>
          )}
          {sleep ? <Moon size={20} /> : <Footprints size={20} />}
        </div>
      </div>
      <div className="headline">
        <strong>{number(mean, sleep ? 1 : 0)}</strong> {sleep ? 'hours' : 'steps'} / day
      </div>
      <p>
        {count}/{rows.length} days recorded
        {!sleep && active.count > 0 && ' · ' + number(active.mean) + ' active min/day'}
      </p>
      {rolling && (
        <p>
          7 days through {dateLabel(last.date)} &middot;{' '}
          {number(sleep ? last.sleep_ma_7d : last.steps_ma_7d, sleep ? 1 : 0)} {sleep ? 'h' : 'steps'}
          /day ({sleep ? last.sleep_observations_7d : last.steps_observations_7d}/7)
        </p>
      )}
      {mean !== null && (
        <Plot
          rows={rows}
          mode={metric}
          view={rolling ? '7-day average' : 'Daily'}
          rangeMean={rolling ? undefined : mean}
        />
      )}
    </section>
  )
}

export default function Charts({ rows, hidden }: Rows & { hidden: boolean }) {
  return (
    <>
      <div className="panels">
        {hidden ? (
          <section className="status">
            <Scale />
            Weight hidden by your profile settings.
          </section>
        ) : (
          <Weight rows={rows} />
        )}
        <EnergySummary rows={rows} />
        <section>
          <div className="split">
            <h2>Energy comparison</h2>
            <small>kcal</small>
          </div>
          {rows.some(
            (row) => row.energy_intake_kcal !== null || row.energy_expenditure_kcal !== null,
          ) ? (
            <EnergyPlot key={rows[0].date + rows.at(-1)!.date} rows={rows} />
          ) : (
            <p className="placeholder">No energy readings in this range.</p>
          )}
        </section>
        <Macros rows={rows} />
      </div>
      <div className="panels context">
        <Context rows={rows} sleep={false} />
        <Context rows={rows} sleep />
      </div>
    </>
  )
}
