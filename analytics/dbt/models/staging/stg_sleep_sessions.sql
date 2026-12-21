select
    events.user_id,
    events.record_id,
    events.source_id,
    events.source_key,
    events.available_at,
    events.zone,

    sleep.started_at,
    sleep.ended_at,
    sleep.asleep_seconds,
    -- Overnight sleep belongs to the local day the user woke up.
    (sleep.ended_at at time zone events.zone)::date as date
from {{ ref('stg_current_records') }} as events
join {{ source('app', 'sleep_sessions') }} as sleep using (user_id, record_id)
where events.kind = 'sleep'
