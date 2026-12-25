-- Only forecasting requests set this transaction-local cutoff.
{% macro available_at_cutoff() %}
    coalesce(nullif(current_setting('trajectory.cutoff_at', true), '')::timestamptz, 'infinity'::timestamptz)
{% endmacro %}
