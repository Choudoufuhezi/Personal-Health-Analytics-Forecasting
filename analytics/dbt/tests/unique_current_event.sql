select user_id, source_id, kind, event_key
from {{ ref('stg_current_records') }}
group by user_id, source_id, kind, event_key
having count(*) > 1
