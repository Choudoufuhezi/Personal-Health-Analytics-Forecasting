"""Record measured target medians without revising a saved prediction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Connection, text

from app.forecasting.history import revision_cutoff

# Revisit scored points after corrections. Even without new measurements a
# target can close in its original zone, which may differ from today's profile.
EVALUATE = text("""
    WITH due AS MATERIALIZED (
        SELECT p.id, p.target_date, r.zone, previous.actual_as_of, previous.actual_kg
        FROM forecasting.forecast_points p
        JOIN forecasting.forecast_runs r ON r.user_id=p.user_id AND r.id=p.run_id
        LEFT JOIN LATERAL (
            SELECT actual_as_of, actual_kg FROM forecasting.forecast_evaluations e
            WHERE e.user_id=p.user_id AND e.point_id=p.id
            ORDER BY actual_as_of DESC LIMIT 1
        ) previous ON true
        WHERE p.user_id=:owner AND r.mode='live' AND r.status='ready'
          AND p.target_date < (CAST(:now AS timestamptz) AT TIME ZONE r.zone)::date
          AND (:recheck OR previous.actual_as_of IS NULL)
          AND (previous.actual_as_of IS NULL OR previous.actual_as_of < :now)
    ), medians AS (
        SELECT z.zone, (b.measured_at AT TIME ZONE z.zone)::date AS day,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY b.weight_kg)::numeric(9,4) AS kg
        FROM (SELECT DISTINCT zone FROM due) z
        CROSS JOIN staging.stg_body_measurements b
        WHERE b.user_id=:owner AND b.methods->>'weight_kg'='measured' AND b.weight_kg IS NOT NULL
        GROUP BY 1, 2
    )
    INSERT INTO forecasting.forecast_evaluations (user_id, point_id, actual_as_of, actual_kg)
    SELECT :owner, d.id, :now, m.kg FROM due d
    LEFT JOIN medians m ON m.zone=d.zone AND m.day=d.target_date
    WHERE d.actual_as_of IS NULL OR d.actual_kg IS DISTINCT FROM m.kg
    ON CONFLICT DO NOTHING
""")


def evaluate(conn: Connection, owner: UUID, now: datetime, *, recheck: bool) -> None:
    with revision_cutoff(conn, now):
        conn.execute(EVALUATE, {"owner": owner, "now": now, "recheck": recheck})
