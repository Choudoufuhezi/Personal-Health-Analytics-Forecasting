-- The daily mart includes missing dates, so each row advances exactly one day.
with rolling_weights as (
    select
        user_id,
        date,
        weight_kg,

        avg(weight_kg) over days_7 as weight_ma_7d,
        avg(weight_kg) over days_14 as weight_ma_14d,
        avg(weight_kg) over days_30 as weight_ma_30d,

        count(weight_kg) over days_7 as weight_observations_7d,
        count(weight_kg) over days_14 as weight_observations_14d,
        count(weight_kg) over days_30 as weight_observations_30d,

        stddev_samp(weight_kg) over days_7 as weight_std_7d,
        weight_kg - lag(weight_kg, 7) over timeline as weight_change_7d,
        weight_kg - lag(weight_kg, 30) over timeline as weight_change_30d,
        array_agg(weight_kg) over days_7 as weights_7d
    from {{ ref('mart_daily_health') }}
    window
        timeline as (partition by user_id order by date),
        days_7 as (timeline rows between 6 preceding and current row),
        days_14 as (timeline rows between 13 preceding and current row),
        days_30 as (timeline rows between 29 preceding and current row)
)

select
    user_id,
    date,
    weight_kg,
    weight_ma_7d,
    weight_ma_14d,
    weight_ma_30d,
    weight_observations_7d,
    weight_observations_14d,
    weight_observations_30d,
    weight_std_7d,
    weight_change_7d,
    weight_change_30d,

    -- PostgreSQL cannot use percentile_cont with OVER. Compute it on each window's array.
    (
        select percentile_cont(0.5) within group (order by daily_weight)
        from unnest(weights_7d) as observations(daily_weight)
    ) as weight_median_7d
from rolling_weights
