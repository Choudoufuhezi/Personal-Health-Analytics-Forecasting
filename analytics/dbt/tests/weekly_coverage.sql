select user_id, week_start
from {{ ref('mart_weekly_summary') }}
where calendar_days not between 1 and 7
   or greatest(weight_days, sleep_days, steps_days, energy_days) > calendar_days
   or extract(isodow from week_start) <> 1
