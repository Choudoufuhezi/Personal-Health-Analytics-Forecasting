import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import {
  ArrowUpRight,
  CalendarDays,
  ChartNoAxesCombined,
  Database,
  Moon,
  RefreshCw,
  Sun,
} from 'lucide-react'
import { dateLabel, history, overview, shift, type Dataset } from './health'
import { ForecastSchedule } from './ForecastSchedule'
import { GoogleAccount, result } from './GoogleAccount'
import { DailyLog } from './Tables'
import { Quality } from './Quality'
import './style.css'
import { MealLogger } from './MealLogger'

const Accuracy = lazy(() => import('./Accuracy'))
const Forecast = lazy(() => import('./Forecast'))
const Charts = lazy(() => import('./Charts'))
const client = new QueryClient({
  defaultOptions: { queries: { retry: 1, gcTime: 0, refetchOnWindowFocus: false } },
})

function Status({ retry, message }: { retry?: () => void; message?: string }) {
  return (
    <section className="status" role="status">
      {retry ? (
        <>
          <h2>Could not load this view</h2>
          <p>Check the local API connection and try again.</p>
          <button onClick={retry}>Retry</button>
        </>
      ) : (
        (message ?? 'Loading health data…')
      )}
    </section>
  )
}

const tabs = ['Overview', 'Trajectory', 'Accuracy', 'Daily log', 'Coverage'] as const
type Tab = (typeof tabs)[number]
type Range = { start: string; end: string }

function DateForm({
  initial,
  apply,
  cancel,
}: {
  initial: Range
  apply: (dates: Range) => void
  cancel: () => void
}) {
  const [start, setStart] = useState(initial.start)
  const [end, setEnd] = useState(initial.end)
  return (
    <form
      className="dates-form"
      onSubmit={(event) => {
        event.preventDefault()
        apply({ start, end })
      }}
    >
      <label>
        From
        <input
          type="date"
          name="start"
          required
          value={start}
          onChange={(event) => setStart(event.target.value)}
        />
      </label>
      <label>
        Through
        <input
          type="date"
          name="end"
          min={start}
          required
          value={end}
          onChange={(event) => setEnd(event.target.value)}
        />
      </label>
      <button className="primary">Apply dates</button>
      <button type="button" onClick={cancel}>
        Cancel
      </button>
    </form>
  )
}

function Dashboard({ dataset, tab }: { dataset: Dataset; tab: Tab }) {
  const [range, setRange] = useState<Range>()
  const [length, setLength] = useState(30)
  const [editing, setEditing] = useState(false)
  const bounds = useQuery({
    queryKey: ['history', dataset],
    queryFn: ({ signal }) => history(dataset, signal),
  })
  const { first, last, hidden = true } = bounds.data ?? {}
  const end = range?.end ?? last ?? ''
  const start = range?.start ?? (end ? shift(end, 1 - length) : '')
  const result = useQuery({
    queryKey: ['overview', dataset, start, end, hidden],
    queryFn: ({ signal }) => overview(dataset, start, end, hidden, signal),
    enabled: tab !== 'Accuracy' && Boolean(start && end),
  })

  if (bounds.isError) return <Status retry={() => bounds.refetch()} />
  if (bounds.isPending) return <Status />
  if (tab === 'Accuracy') {
    if (hidden) return <Status message="Weight hidden by your profile settings." />
    return <Suspense fallback={<Status />}><Accuracy dataset={dataset} /></Suspense>
  }
  if ((!last || !first) && tab === 'Trajectory' && dataset === 'personal' && !hidden)
    return <Suspense fallback={<Status />}><Forecast rows={[]} dataset={dataset} /></Suspense>
  if (!last || !first)
    return (
      <Status
        message={
          dataset === 'personal'
            ? 'No chart data yet. Sync Fitbit, add measurements through the API or switch to Demo.'
            : 'No demo records yet. Run the Compose initialization first.'
        }
      />
    )

  const rows = result.data?.rows ?? []
  const period = dateLabel(start, start.slice(0, 4) !== end.slice(0, 4)) + ' – ' + dateLabel(end, true)
  return (
    <>
      <div className="toolbar">
        <div>
          <h1>{tab === 'Overview' ? 'Health overview' : tab}</h1>
          <button className="dates" aria-expanded={editing} onClick={() => setEditing(!editing)}>
            <CalendarDays size={16} />
            {period}
          </button>
        </div>
        <div className="seg" role="group" aria-label="Date range">
          {[7, 14, 30, 90].map((n) => (
            <button
              key={n}
              aria-pressed={!range && n === length}
              onClick={() => {
                setLength(n)
                setRange(undefined)
                setEditing(false)
              }}
            >
              {n}D
            </button>
          ))}
          <button aria-pressed={!!range} aria-expanded={editing} onClick={() => setEditing(!editing)}>
            Custom
          </button>
        </div>
      </div>
      {editing && (
        <DateForm
          initial={{ start, end }}
          cancel={() => setEditing(false)}
          apply={(dates) => {
            setRange(dates)
            setEditing(false)
          }}
        />
      )}
      {result.isError ? (
        <Status retry={() => result.refetch()} />
      ) : result.isPending ? (
        <Status />
      ) : !rows.length ? (
        <Status message="No records for these dates. Select a preset to return to the latest records." />
      ) : (
        <>
          {(start < first || end > last) && (
            <p className="mb-4">
              Available history within this range · {dateLabel(rows[0].date, true)} –{' '}
              {dateLabel(rows.at(-1)!.date, true)}
            </p>
          )}
          {tab === 'Overview' && (
            <Suspense fallback={<Status />}>
              <Charts rows={rows} hidden={hidden} />
            </Suspense>
          )}
          {tab === 'Trajectory' && (hidden ? (
            <Status message="Weight hidden by your profile settings." />
          ) : (
            <Suspense fallback={<Status />}>
              <Forecast rows={rows} dataset={dataset} custom={!!range} />
            </Suspense>
          ))}
          {tab === 'Daily log' && <DailyLog rows={rows} hidden={hidden} />}
          {tab === 'Coverage' && <Quality dataset={dataset} coverage={result.data.coverage} rows={rows} hidden={hidden} />}
        </>
      )}
    </>
  )
}

function App() {
  const [dataset, setDataset] = useState<Dataset>(
    result && result !== 'signed_out' ? 'personal' : 'demo',
  )
  const [tab, setTab] = useState<Tab>('Overview')
  const [dark, setDark] = useState(matchMedia('(prefers-color-scheme: dark)').matches)
  const [version, refresh] = useState(0)
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  }, [dark])
  return (
    <>
      <header>
        <div className="wrap top">
          <div className="brand">
            <span>
              <ChartNoAxesCombined size={23} />
            </span>
            Trajectory
          </div>
          <nav aria-label="Dashboard">
            {tabs.map((name) => (
              <button
                key={name}
                aria-current={tab === name ? 'page' : undefined}
                onClick={() => setTab(name)}
              >
                {name}
              </button>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            <label className="dataset">
              <Database size={15} />
              <select
                aria-label="Dataset"
                value={dataset}
                onChange={(e) => setDataset(e.target.value as Dataset)}
              >
                <option value="demo">Demo</option>
                <option value="personal">Personal</option>
              </select>
            </label>
            <button aria-label="Refresh data" title="Refresh data" onClick={() => refresh(version + 1)}>
              <RefreshCw size={17} />
            </button>
            <button
              aria-label="Dark mode"
              title="Dark mode"
              aria-pressed={dark}
              onClick={() => setDark(!dark)}
            >
              {dark ? <Sun size={19} /> : <Moon size={19} />}
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        {dataset === 'personal' ? (
          <GoogleAccount key={version}>
            <ForecastSchedule visible={tab === 'Trajectory'} />
            {tab === 'Overview' && <MealLogger />}
            <Dashboard dataset={dataset} tab={tab} />
          </GoogleAccount>
        ) : (
          <Dashboard key={version} dataset={dataset} tab={tab} />
        )}
        <footer className="flex flex-wrap justify-between gap-3">
          <span>
            {dataset === 'demo' ? 'Demo · Fictional records' : 'Personal · Local records'}
            {dataset === 'demo' && ' · Read only'}
          </span>
          {tab === 'Overview' && (
            <button
              onClick={() => {
                setTab('Daily log')
                window.scrollTo(0, 0)
              }}
            >
              View daily log <ArrowUpRight size={16} />
            </button>
          )}
        </footer>
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
)
