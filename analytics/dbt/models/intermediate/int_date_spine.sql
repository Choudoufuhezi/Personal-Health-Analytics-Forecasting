with observation_dates as (
    select user_id, date from {{ ref('stg_body_measurements') }}
    union all
    select user_id, date from {{ ref('stg_nutrition_daily') }}
    union all
    select user_id, date from {{ ref('stg_activity_daily') }}
    union all
    select user_id, date from {{ ref('stg_sleep_sessions') }}
),

user_bounds as (
    select
        user_id,
        min(date) as first_day,
        max(date) as last_day
    from observation_dates
    group by user_id
)

-- Integer offsets include both endpoints and keep days independent of UTC offsets.
select
    user_id,
    first_day + day_offset as date
from user_bounds
cross join lateral generate_series(0, last_day - first_day) as days(day_offset)
