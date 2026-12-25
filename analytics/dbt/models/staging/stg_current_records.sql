-- Rank before filtering. A deletion or suspect correction hides every earlier version.
with ranked_revisions as (
    select
        id as record_id,
        user_id,
        source_id,
        kind,
        event_key,
        revision,
        operation,
        quality,
        zone,
        created_at as available_at,
        row_number() over (
            partition by user_id, source_id, kind, event_key
            order by revision desc
        ) as position
    from {{ source('raw', 'source_records') }}
    where created_at <= {{ available_at_cutoff() }}
)

select
    revisions.*,
    sources.source_key,
    sources.priority
from ranked_revisions as revisions
join {{ source('app', 'data_sources') }} as sources
    on sources.id = revisions.source_id
    and sources.user_id = revisions.user_id
where revisions.position = 1
    and revisions.operation = 'upsert'
    and revisions.quality = 'accepted'
