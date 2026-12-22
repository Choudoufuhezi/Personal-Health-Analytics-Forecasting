import { dateLabel, number, type Coverage, type Row } from './health'

const names: Record<string, string> = {
  weight: 'Body weight',
  activity: 'Activity record',
  steps: 'Steps',
  sleep: 'Sleep',
  energy: 'Expenditure',
  intake: 'Intake',
  balance: 'Energy balance',
  carbohydrate: 'Carbohydrates',
  protein: 'Protein',
  fat: 'Fat',
}

export function Quality({ coverage }: { coverage: Coverage[] }) {
  return (
    <section>
      <h2>Days with a reading</h2>
      <p>Only dates within recorded history count. Balance requires both intake and expenditure.</p>
      {coverage.map(({ metric, observed_days, expected_days }) => (
        <div key={metric} className="quality">
          <div className="split">
            <span>{names[metric] ?? metric}</span>
            <span>
              {observed_days} / {expected_days} days · {number((100 * observed_days) / expected_days, 1)}
              %
            </span>
          </div>
          <div className="track">
            <div style={{ width: (100 * observed_days) / expected_days + '%' }} />
          </div>
        </div>
      ))}
    </section>
  )
}

export function DailyLog({ rows, hidden }: { rows: Row[]; hidden: boolean }) {
  return (
    <section>
      <div className="split">
        <h2>{rows.length} calendar days</h2>
        <p>— Missing or unavailable</p>
      </div>
      <div className="scroll" role="region" aria-label="Daily observations" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th>Date</th>
              {!hidden && (
                <>
                  <th>
                    Weight
                    <br />
                    kg
                  </th>
                  <th>
                    7D avg
                    <br />
                    kg
                  </th>
                </>
              )}
              <th>
                Intake
                <br />
                kcal
              </th>
              <th>
                Expenditure
                <br />
                kcal
              </th>
              <th>
                Balance
                <br />
                kcal
              </th>
              <th>
                Protein
                <br />g
              </th>
              <th>
                Carbs
                <br />g
              </th>
              <th>
                Fat
                <br />g
              </th>
              <th>Steps</th>
              <th>
                Active
                <br />
                min
              </th>
              <th>
                Sleep
                <br />h
              </th>
            </tr>
          </thead>
          <tbody>
            {rows
              .slice()
              .reverse()
              .map((r) => (
                <tr key={r.date}>
                  <th scope="row">{dateLabel(r.date, true)}</th>
                  {!hidden && (
                    <>
                      <td>{number(r.weight_kg, 2)}</td>
                      <td>{number(r.weight_ma_7d, 2)}</td>
                    </>
                  )}
                  <td>{number(r.energy_intake_kcal)}</td>
                  <td>{number(r.energy_expenditure_kcal)}</td>
                  <td>{number(r.energy_balance_kcal, 0, true)}</td>
                  <td>{number(r.protein_g, 1)}</td>
                  <td>{number(r.carbohydrate_g, 1)}</td>
                  <td>{number(r.fat_g, 1)}</td>
                  <td>{number(r.steps)}</td>
                  <td>{number(r.active_minutes, 1)}</td>
                  <td>{number(r.sleep_hours, 2)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
