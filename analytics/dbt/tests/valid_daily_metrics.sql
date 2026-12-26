select user_id, date
from {{ ref('mart_daily_health') }}
left join {{ source('app', 'user_profiles') }} as profile using (user_id)
where weight_kg <= 0
   or body_fat_pct not between 0 and 100
   or energy_balance_kcal is distinct from (
        case when nutrition_logging_status = 'complete'
            and date < (transaction_timestamp() at time zone profile.timezone)::date
        then energy_intake_kcal - energy_expenditure_kcal end
   )
   or missing_intake <> (energy_intake_kcal is null)
   or steps < 0
   or sleep_hours < 0
   or distance_km < 0
   or ((has_overlap or incomplete_sleep) and sleep_hours is not null)
   or (weight_kg is null) <> (measured_weight_count = 0)
   or (measured_weight_count + other_weight_count > measurement_count)
