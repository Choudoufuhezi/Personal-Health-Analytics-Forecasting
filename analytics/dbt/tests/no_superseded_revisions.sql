select current_row.record_id
from {{ ref('stg_current_records') }} current_row
join {{ source('raw', 'source_records') }} other
    using (user_id, source_id, kind, event_key)
where other.revision > current_row.revision
   or current_row.quality <> 'accepted'
   or current_row.operation <> 'upsert'
