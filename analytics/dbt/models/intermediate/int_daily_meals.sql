-- SUM skips nulls. Require every portion for each nutrient independently
-- so an incomplete macro does not invalidate the day's recorded energy.
select
    user_id,
    date,
    array_agg(distinct record_id order by record_id) as meal_record_ids,
    case when count(energy_kcal) = count(*) then round(sum(energy_kcal), 2) end as energy_intake_kcal,
    case when count(protein_g) = count(*) then round(sum(protein_g), 2) end as protein_g,
    case when count(carbohydrate_g) = count(*) then round(sum(carbohydrate_g), 2) end as carbohydrate_g,
    case when count(fat_g) = count(*) then round(sum(fat_g), 2) end as fat_g,
    count(*) filter (where nutrition_source = 'ai_estimated') as ai_estimated_items
from {{ ref('stg_meal_items') }}
group by user_id, date
