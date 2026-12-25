-- Apply the daily override separately to each nutrient, including explicit zero.
with combined as (
    select
        user_id,
        date,
        reports.nutrition_record_id,
        reports.nutrition_source as report_source,
        meals.meal_record_ids,
        case
            when reports.energy_intake_kcal is not null then 'complete'
            when meals.meal_record_ids is null then 'missing'
            when meals.energy_intake_kcal is null then 'unknown'
            when reviews.complete and reviews.meal_ids = meals.meal_record_ids then 'complete'
            else 'partial'
        end as nutrition_logging_status,
        reports.reported_expenditure_kcal,
        coalesce(reports.energy_intake_kcal, meals.energy_intake_kcal) as energy_intake_kcal,
        coalesce(reports.protein_g, meals.protein_g) as protein_g,
        coalesce(reports.carbohydrate_g, meals.carbohydrate_g) as carbohydrate_g,
        coalesce(reports.fat_g, meals.fat_g) as fat_g,
        num_nonnulls(reports.energy_intake_kcal, reports.protein_g,
                     reports.carbohydrate_g, reports.fat_g) as reported_fields
    from {{ ref('stg_nutrition_daily') }} as reports
    full join {{ ref('int_daily_meals') }} as meals using (user_id, date)
    left join {{ ref('int_latest_reviews') }} as reviews using (user_id, date)
),

sources as (
    select
        *,
        num_nonnulls(energy_intake_kcal, protein_g, carbohydrate_g, fat_g)
            > reported_fields as meals_fill_gaps
    from combined
)

select
    user_id,
    date,
    nutrition_record_id,
    nutrition_logging_status,
    case
        when nutrition_record_id is null or (meals_fill_gaps and reported_fields = 0) then 'meals'
        when meals_fill_gaps then 'mixed'
        else report_source
    end as nutrition_source,
    case when nutrition_record_id is null or meals_fill_gaps then meal_record_ids end as meal_record_ids,
    energy_intake_kcal,
    protein_g,
    carbohydrate_g,
    fat_g,
    reported_expenditure_kcal
from sources
