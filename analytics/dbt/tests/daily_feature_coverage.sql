-- Every pair consumes one observation from each input, even when its balance is zero.
select user_id, date
from {{ ref('mart_daily_features') }}
where balance_observations_7d > least(intake_observations_7d, expenditure_observations_7d)
{% for metric in ['intake', 'expenditure', 'balance', 'steps', 'sleep', 'active_minutes'] %}
   or {{ metric }}_observations_7d not between 0 and 7
   or ({{ metric }}_ma_7d is null) <> ({{ metric }}_observations_7d = 0)
{% endfor %}
