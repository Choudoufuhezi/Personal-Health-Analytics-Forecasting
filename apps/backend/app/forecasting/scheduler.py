"""Run separately from HTTP workers. No OAuth credentials or Demo access."""

import logging
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler  # type: ignore[import-untyped]
from sqlalchemy import Connection, text

from app.db import Dataset, check_identity, engine
from app.forecasting.evaluate import evaluate
from app.forecasting.schedule import daily_request, generate, read_state
from app.profiles import local_owner


def process(conn: Connection, last_weight_revision: int | None) -> int | None:
    check_identity(conn, Dataset.personal)
    if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(619009)")):
        return last_weight_revision
    owner = local_owner(conn)
    state = read_state(conn, owner)
    if state.hide_weight:
        return None
    request = daily_request(state.cutoff, state.timezone)
    if request:
        generate(conn, owner, request)
    evaluate(conn, owner, state.cutoff, recheck=state.weight_revision != last_weight_revision)
    return state.weight_revision


class Worker:
    # A restart forces reconciliation. Only advance this hint after commit.
    last_weight_revision: int | None = None

    def tick(self) -> None:
        store = engine(Dataset.personal).execution_options(isolation_level="REPEATABLE READ")
        try:
            with store.begin() as conn:
                revision = process(conn, self.last_weight_revision)
            self.last_weight_revision = revision
        except Exception as exc:
            # Exception messages can contain personal input values.
            logging.error("Forecast check failed (%s). Retrying next minute.", type(exc).__name__)


def main() -> None:
    scheduler = BlockingScheduler(timezone=UTC)
    scheduler.add_job(
        Worker().tick,
        "cron",
        second=0,
        next_run_time=datetime.now(UTC),
        coalesce=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    scheduler.start()


if __name__ == "__main__":
    main()
