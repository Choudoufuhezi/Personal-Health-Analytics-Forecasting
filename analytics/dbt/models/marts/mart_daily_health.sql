-- Preserve empty days for calendar windows. Only counts default to zero.
select
    calendar.user_id,
    calendar.date,

    body.weight_kg,
    body.weight_mean_kg,
    body.weight_min_kg,
    body.weight_max_kg,
    body.body_fat_pct,
    body.lean_mass_kg,
    body.skeletal_muscle_kg,
    body.waist_cm,
    coalesce(body.measurement_count, 0) as measurement_count,
    coalesce(body.measured_weight_count, 0) as measured_weight_count,
    coalesce(body.other_weight_count, 0) as other_weight_count,
    body.body_record_ids,

    activity.steps,
    activity.distance_km,
    activity.active_minutes,
    coalesce(activity.energy_expenditure_kcal, nutrition.reported_expenditure_kcal)
        as energy_expenditure_kcal,
    case
        when activity.energy_expenditure_kcal is not null then 'activity'
        when nutrition.reported_expenditure_kcal is not null then 'nutrition'
    end as expenditure_origin,
    nutrition.energy_intake_kcal,
    nutrition.protein_g,
    nutrition.carbohydrate_g,
    nutrition.fat_g,
    nutrition.nutrition_record_id,
    nutrition.nutrition_source,
    coalesce(nutrition.nutrition_logging_status, 'missing') as nutrition_logging_status,
    nutrition.meal_record_ids,
    nutrition.energy_intake_kcal is null as missing_intake,
    -- A logged portion is useful even when a full-day comparison is premature.
    case
        when nutrition.nutrition_logging_status = 'complete'
            and calendar.date < (transaction_timestamp() at time zone profile.timezone)::date
        then nutrition.energy_intake_kcal
            - coalesce(activity.energy_expenditure_kcal, nutrition.reported_expenditure_kcal)
    end as energy_balance_kcal,
    activity.activity_source,
    activity.activity_source_id,
    activity.activity_record_id,

    sleep.sleep_hours,
    coalesce(sleep.sleep_session_count, 0) as sleep_session_count,
    sleep.first_sleep_start,
    sleep.last_sleep_end,
    sleep.has_overlap,
    sleep.incomplete_sleep,
    sleep.sleep_record_ids,

    body.weight_kg is null as missing_weight,
    activity.activity_record_id is null as missing_activity,
    sleep.sleep_hours is null as missing_sleep
from {{ ref('int_date_spine') }} as calendar
left join {{ source('app', 'user_profiles') }} as profile using (user_id)
left join {{ ref('int_daily_body') }} as body using (user_id, date)
left join {{ ref('int_daily_activity') }} as activity using (user_id, date)
left join {{ ref('int_daily_nutrition') }} as nutrition using (user_id, date)
left join {{ ref('int_daily_sleep') }} as sleep using (user_id, date)
