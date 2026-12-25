select distinct on (user_id, local_date)
    user_id, local_date as date, meal_ids, complete, id as review_id
from {{ source('app', 'meal_day_reviews') }}
where created_at <= {{ available_at_cutoff() }}
order by user_id, local_date, id desc
