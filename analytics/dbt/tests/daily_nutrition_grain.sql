-- A current meal or a daily report must map to exactly one analytics day.
with expected as (
    select user_id, date from {{ ref('stg_meal_items') }}
    union
    select user_id, date from {{ ref('stg_nutrition_daily') }}
)

select user_id, date
from expected
left join {{ ref('mart_daily_health') }} as daily using (user_id, date)
group by user_id, date
having count(daily.date) <> 1 or count(daily.nutrition_source) <> 1
