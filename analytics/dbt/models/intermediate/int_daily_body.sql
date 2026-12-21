with observations as (
    select
        *,
        -- Only direct measurements feed weight trends. Keep other weights for coverage.
        case
            when methods ->> 'weight_kg' = 'measured' then weight_kg
        end as measured_kg
    from {{ ref('stg_body_measurements') }}
)

select
    user_id,
    date,
    count(*) as measurement_count,
    count(measured_kg) as measured_weight_count,
    count(weight_kg) - count(measured_kg) as other_weight_count,

    percentile_cont(0.5) within group (order by measured_kg) as weight_kg,
    avg(measured_kg) as weight_mean_kg,
    min(measured_kg) as weight_min_kg,
    max(measured_kg) as weight_max_kg,

    -- Other metrics include estimates. The IDs link back to each method.
    percentile_cont(0.5) within group (order by body_fat_pct) as body_fat_pct,
    percentile_cont(0.5) within group (order by lean_mass_kg) as lean_mass_kg,
    percentile_cont(0.5) within group (order by skeletal_muscle_kg) as skeletal_muscle_kg,
    percentile_cont(0.5) within group (order by waist_cm) as waist_cm,
    array_agg(record_id order by measured_at, record_id) as body_record_ids
from observations
group by user_id, date
