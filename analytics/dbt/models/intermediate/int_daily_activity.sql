-- Keep one whole row. Do not fill gaps with values from a lower-priority device.
select distinct on (user_id, date)
    user_id,
    date,
    record_id as activity_record_id,
    source_id as activity_source_id,
    source_key as activity_source,

    steps,
    distance_m / 1000.0 as distance_km,
    active_seconds / 60.0 as active_minutes,
    energy_kcal as energy_expenditure_kcal
from {{ ref('stg_activity_daily') }}
-- Lowest priority number wins. Use stable tie breakers for equal priorities.
order by user_id, date, priority, source_key, record_id
