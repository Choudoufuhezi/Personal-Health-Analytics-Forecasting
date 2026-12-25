-- Keep forecast eligibility separate from observed meal totals and dashboard coverage.
select user_id, date, weight_kg as weight, steps, active_minutes, sleep_hours as sleep,
       has_overlap, incomplete_sleep, nutrition_logging_status,
       energy_intake_kcal as intake, energy_expenditure_kcal as expenditure
from {{ ref('mart_daily_health') }}
