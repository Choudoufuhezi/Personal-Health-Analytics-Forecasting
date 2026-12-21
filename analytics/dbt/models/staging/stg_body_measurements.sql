select
    events.user_id,
    events.record_id,
    events.source_id,
    events.source_key,
    events.available_at,
    events.zone,

    body.measured_at,
    (body.measured_at at time zone events.zone)::date as date,
    body.methods,
    body.weight_kg,
    body.body_fat_pct,
    body.lean_mass_kg,
    body.skeletal_muscle_kg,
    body.waist_cm
from {{ ref('stg_current_records') }} as events
join {{ source('app', 'body_measurements') }} as body using (user_id, record_id)
where events.kind = 'body'
