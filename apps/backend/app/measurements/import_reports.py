"""Persist row diagnostics and serve reports for new or replayed CSV imports."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.measurements.models import ImportReport, RowIssue
from app.measurements.store import MeasurementStore
from app.schema_v1 import issues, records, runs


def record_issue(store: MeasurementStore, run_id: UUID, issue: RowIssue) -> None:
    """Keep rejected values out of the issue log."""
    severity = "info" if issue.code == "duplicate" else "error"
    store.conn.execute(
        issues.insert().values(
            user_id=store.owner,
            run_id=run_id,
            severity=severity,
            **issue.model_dump(),
        )
    )


def read_import_report(store: MeasurementStore, run_id: UUID) -> ImportReport:
    """Reconstruct the original outcome, even after later measurement edits."""
    status = store.conn.scalar(
        select(runs.c.status).where(
            runs.c.id == run_id, runs.c.user_id == store.owner, runs.c.request_key.like("csv:%")
        )
    )
    if not status:
        raise HTTPException(404, "CSV run not found")

    measurement_ids = store.conn.scalars(
        select(records.c.id)
        .where(records.c.user_id == store.owner, records.c.run_id == run_id)
        .order_by(records.c.id)
    ).all()

    issue_query = (
        select(issues.c.row_number, issues.c.code, issues.c.field_name)
        .where(issues.c.run_id == run_id, issues.c.user_id == store.owner)
        .order_by(issues.c.row_number)
    )
    row_issues = [
        RowIssue.model_validate(row) for row in store.conn.execute(issue_query).mappings()
    ]

    duplicates = sum(issue.code == "duplicate" for issue in row_issues)
    return ImportReport(
        dataset=store.dataset,
        run_id=run_id,
        status=status,
        accepted=len(measurement_ids),
        measurement_ids=list(measurement_ids),
        duplicates=duplicates,
        rejected=len(row_issues) - duplicates,
        issues=row_issues,
    )
