-- Check overlaps across the full timeline before grouping by wake date.
with session_neighbors as (
    select
        *,
        -- A long session can contain several shorter ones, so lag alone is insufficient.
        max(ended_at) over (
            timeline rows between unbounded preceding and 1 preceding
        ) as latest_prior_end,
        lead(started_at) over timeline as next_start
    from {{ ref('stg_sleep_sessions') }}
    window timeline as (
        partition by user_id
        order by started_at, ended_at, record_id
    )
),

daily_sessions as (
    select
        user_id,
        date,
        count(*) as sleep_session_count,
        min(started_at) as first_sleep_start,
        max(ended_at) as last_sleep_end,

        -- Flag both sessions in an overlap. Touching endpoints are allowed.
        bool_or(
            coalesce(started_at < latest_prior_end, false)
            or coalesce(ended_at > next_start, false)
        ) as has_overlap,
        bool_or(asleep_seconds is null) as incomplete_sleep,

        sum(asleep_seconds) as total_seconds,
        array_agg(record_id order by started_at, record_id) as sleep_record_ids
    from session_neighbors
    group by user_id, date
)

select
    user_id,
    date,
    sleep_session_count,
    first_sleep_start,
    last_sleep_end,
    has_overlap,
    incomplete_sleep,
    sleep_record_ids,
    case
        when not has_overlap and not incomplete_sleep then total_seconds / 3600.0
    end as sleep_hours
from daily_sessions
