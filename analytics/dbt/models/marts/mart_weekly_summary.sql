-- Group by the local Monday. Report actual coverage alongside each statistic.
with calendar_weeks as (
    select
        user_id,
        date_trunc('week', date::timestamp)::date as week_start,
        date,
        weight_kg,
        steps,
        sleep_hours,
        energy_expenditure_kcal
    from {{ ref('mart_daily_health') }}
)

select
    user_id,
    week_start,
    min(date) as first_date,
    max(date) as last_date,
    count(*) as calendar_days,

    avg(weight_kg) as avg_weight_kg,
    count(weight_kg) as weight_days,
    sum(steps) as total_steps,
    count(steps) as steps_days,
    avg(sleep_hours) as avg_sleep_hours,
    count(sleep_hours) as sleep_days,
    avg(energy_expenditure_kcal) as avg_energy_kcal,
    count(energy_expenditure_kcal) as energy_days
from calendar_weeks
group by user_id, week_start
