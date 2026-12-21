select
    events.user_id,
    events.record_id,
    events.source_id,
    events.source_key,
    events.priority,
    events.available_at,

    activity.local_date as date,
    activity.steps,
    activity.distance_m,
    activity.active_seconds,
    activity.energy_kcal
from {{ ref('stg_current_records') }} as events
join {{ source('app', 'activity_daily') }} as activity using (user_id, record_id)
where events.kind = 'activity'
