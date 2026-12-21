-- Keep daily flags so the API can aggregate coverage for any requested date range.
select
    daily.user_id,
    daily.date,
    coverage.metric,
    coverage.observed
from {{ ref('mart_daily_health') }} as daily
cross join lateral (
    values
        ('weight', not daily.missing_weight),
        ('activity', not daily.missing_activity),
        ('steps', daily.steps is not null),
        ('sleep', not daily.missing_sleep),
        ('intake', daily.energy_intake_kcal is not null),
        ('protein', daily.protein_g is not null),
        ('carbohydrate', daily.carbohydrate_g is not null),
        ('fat', daily.fat_g is not null),
        ('balance', daily.energy_balance_kcal is not null),
        ('energy', daily.energy_expenditure_kcal is not null)
) as coverage(metric, observed)
