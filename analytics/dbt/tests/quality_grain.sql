select user_id, date
from {{ ref('mart_data_quality') }}
group by user_id, date
having count(*) <> 10
    or count(distinct metric) <> 10
