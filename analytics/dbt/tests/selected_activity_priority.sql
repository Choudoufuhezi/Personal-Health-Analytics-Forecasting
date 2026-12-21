select chosen.user_id, chosen.date
from {{ ref('int_daily_activity') }} as chosen
join {{ ref('stg_activity_daily') }} as actual
    on chosen.activity_record_id = actual.record_id
join {{ ref('stg_activity_daily') }} as candidate
    on candidate.user_id = chosen.user_id
    and candidate.date = chosen.date
where (candidate.priority, candidate.source_key, candidate.record_id)
    < (actual.priority, actual.source_key, actual.record_id)
   or chosen.steps is distinct from actual.steps
