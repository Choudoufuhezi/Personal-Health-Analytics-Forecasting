-- Check the row-based window independently using a date range.
with expected as (
    select
        user_id,
        date,
        count(weight_kg) over last_week as observations,
        avg(weight_kg) over last_week as average
    from {{ ref('mart_daily_health') }}
    window last_week as (
        partition by user_id
        order by date
        range between interval '6 days' preceding and current row
    )
)

select actual.user_id, actual.date
from {{ ref('mart_body_trends') }} actual
join expected using (user_id, date)
where actual.weight_observations_7d <> expected.observations
   or (actual.weight_ma_7d is null) <> (expected.average is null)
   or abs(actual.weight_ma_7d - expected.average) > 0.000001
   or actual.weight_observations_14d not between 0 and 14
   or actual.weight_observations_30d not between 0 and 30
