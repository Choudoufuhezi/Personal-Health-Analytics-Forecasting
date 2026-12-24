-- Current-history features as of each local date. Compute before API range filters.
-- Never reconstruct a historical forecast from these latest revisions.
{% set metrics = {
    'intake': 'energy_intake_kcal',
    'expenditure': 'energy_expenditure_kcal',
    'balance': 'energy_balance_kcal',
    'steps': 'steps',
    'sleep': 'sleep_hours',
    'active_minutes': 'active_minutes'
} %}

select
    daily.*
    {% for name, column in metrics.items() %}
    , avg({{ column }}) over last_week as {{ name }}_ma_7d
    , count({{ column }}) over last_week as {{ name }}_observations_7d
    , lag({{ column }}) over timeline as {{ name }}_lag_1d
    {% endfor %}
from {{ ref('mart_daily_health') }} as daily
window
    timeline as (partition by user_id order by date),
    last_week as (timeline rows between 6 preceding and current row)
