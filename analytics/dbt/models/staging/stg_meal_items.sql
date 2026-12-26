-- Only confirmed portions on the latest accepted revision. The database
-- already scales each nutrient by the confirmed weight.
select
    meals.user_id,
    meals.local_date as date,
    meals.record_id,
    items.position,
    items.energy_kcal,
    items.protein_g,
    items.carbohydrate_g,
    items.fat_g,
    items.nutrition_source
from {{ source('app', 'meals') }} as meals
join {{ ref('stg_current_records') }} as current_record using (user_id, record_id)
join {{ source('app', 'meal_items') }} as items using (user_id, record_id)
where current_record.kind = 'meal'
