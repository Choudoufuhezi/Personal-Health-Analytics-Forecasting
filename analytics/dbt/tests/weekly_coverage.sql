select user_id, week_start
from {{ ref('mart_weekly_summary') }}
where calendar_days not between 1 and 7
   or greatest(weight_days, sleep_days, steps_days, energy_days,
               intake_days, protein_days, carbohydrate_days, fat_days) > calendar_days
   or balance_days > least(energy_days, intake_days)
   or extract(isodow from week_start) <> 1
