-- A single revision stream per owner and local date, enforced by migration 0002.
select
    totals.user_id,
    totals.local_date as date,
    totals.record_id as nutrition_record_id,
    current_record.source_key as nutrition_source,
    totals.energy_intake_kcal,
    totals.protein_g,
    totals.carbohydrate_g,
    totals.fat_g,
    totals.reported_expenditure_kcal
from {{ source('app', 'nutrition_daily') }} as totals
join {{ ref('stg_current_records') }} as current_record using (user_id, record_id)
where current_record.kind = 'nutrition'
