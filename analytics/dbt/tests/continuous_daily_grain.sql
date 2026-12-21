select user_id
from {{ ref('mart_daily_health') }}
group by user_id
having count(*) <> count(distinct date)
    or count(*) <> max(date) - min(date) + 1
