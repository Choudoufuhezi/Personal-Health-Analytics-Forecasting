"""Personal-only Google Health sync. Publish a whole run or roll it back."""

import hashlib
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select, text

from app import google_auth
from app.db import Dataset, engine
from app.fitbit_records import (
    activity_days,
    activity_values,
    sleep_sessions,
    sleep_values,
    weight_samples,
    weight_values,
)
from app.google_health import FAMILY, HealthReader
from app.measurements.store import MeasurementStore
from app.schema_v1 import activity, body, records, sleep

router = APIRouter(prefix="/api/v1/google", tags=["Google"])
SOURCE = "google-health:all-sources"


def checkpoint(store: MeasurementStore, digest: str) -> dict:
    rows = store.conn.execute(
        text("SELECT * FROM app.google_sync_state WHERE user_id = :owner"),
        {"owner": store.owner},
    )
    result = {}
    for row in rows:
        if row.account_digest != digest:
            raise HTTPException(409, "Google account differs from the previous import")
        result[row.stream] = (row.end_exclusive, row.run_id)
    return result


def sync_start(end: date, previous: date | None, backfill: bool) -> date:
    if backfill:
        return end - timedelta(days=90)
    week = end - timedelta(days=7)
    # Catch up after offline periods and always reread the latest completed week.
    return min(week, previous) if previous else week


def publish(store: MeasurementStore, digest: str, end: date, starts: dict, batches: dict) -> dict:
    source = store.source(SOURCE, "google_health")
    run = store.start_run(source, f"google:{uuid4()}")
    report: dict = {"through": end - timedelta(days=1), "streams": {}}
    for kind, items in batches.items():
        record_kind = "body" if kind == "weight" else kind
        added = changed = unchanged = 0
        query = (
            select(records.c.event_key, records.c.revision, records.c.payload, records.c.zone)
            .where(
                records.c.user_id == store.owner,
                records.c.source_id == source,
                records.c.kind == record_kind,
                records.c.event_key.in_(items.keys()),
            )
            .distinct(records.c.event_key)
            .order_by(records.c.event_key, records.c.revision.desc())
        )
        previous = {row.event_key: row for row in store.conn.execute(query)}
        for key, incoming in items.items():
            old = previous.get(key)
            # Preserve local deletions and explicit edits made via the body API.
            if old and (old.payload is None or (kind == "weight" and "raw" not in old.payload)):
                unchanged += 1
                continue
            if kind == "activity":
                # Late or partial daily results must not erase other measures.
                parts = {**(old.payload["raw"] if old else {}), **incoming}
                values = activity_values(key, parts)
                if len(values) == 1:
                    continue
                table = activity
            elif kind == "weight":
                parts = incoming
                values = weight_values(parts)
                table = body
            elif kind == "sleep":
                parts = incoming
                values = sleep_values(parts)
                table = sleep
            else:
                raise ValueError("Unsupported stream")
            payload = {"family": FAMILY, "raw": parts}
            if old and old.payload == payload:
                unchanged += 1
                continue
            rid = uuid4()
            store.conn.execute(
                records.insert().values(
                    id=rid,
                    user_id=store.owner,
                    source_id=source,
                    run_id=run,
                    kind=record_kind,
                    event_key=key,
                    revision=old.revision + 1 if old else 1,
                    zone=old.zone if old else store.profile.timezone,
                    operation="upsert",
                    quality="accepted",
                    payload=payload,
                )
            )
            store.conn.execute(table.insert().values(user_id=store.owner, record_id=rid, **values))
            if old:
                changed += 1
            else:
                added += 1

        store.conn.execute(
            text("""
            INSERT INTO app.google_sync_state
              (user_id, source_id, stream, account_digest, start_date, end_exclusive, run_id)
            VALUES (:owner, :source, :kind, :digest, :start, :end, :run)
            ON CONFLICT (user_id, source_id, stream) DO UPDATE SET
                start_date = excluded.start_date, end_exclusive = excluded.end_exclusive,
                run_id = excluded.run_id
        """),
            dict(
                owner=store.owner,
                source=source,
                kind=kind,
                digest=digest,
                start=starts[kind],
                end=end,
                run=run,
            ),
        )
        report["streams"][kind] = dict(
            start=starts[kind], added=added, changed=changed, unchanged=unchanged
        )
    store.finish_run(run)
    return report


def sync(
    *, backfill: bool = False, weight_only: bool = False, request: Request | None = None
) -> dict:
    config = google_auth.google.settings()
    account = google_auth.load(config)
    if not account.get("permissions"):
        raise HTTPException(403, "Connect Fitbit first")
    digest = hashlib.sha256(account["subject"].encode()).hexdigest()
    db = engine(Dataset.personal)
    with db.connect() as conn:
        store = MeasurementStore(conn, Dataset.personal, writing=False)
        zone = store.profile.timezone
        before = checkpoint(store, digest)
    end = datetime.now(ZoneInfo(zone)).date()
    readers = {"activity": activity_days, "sleep": sleep_sessions, "weight": weight_samples}
    if weight_only:
        if "weight" not in account["permissions"]:
            raise HTTPException(403, "Connect Google Health weight first")
        readers = {"weight": weight_samples}
    starts = {
        kind: sync_start(end, before[kind][0] if kind in before else None, backfill)
        for kind in readers
        if kind in account["permissions"]
    }
    try:
        with httpx.Client(timeout=20) as client:
            reader = HealthReader(client, zone)
            batches = {kind: readers[kind](reader, start, end) for kind, start in starts.items()}
        with db.begin() as conn:
            store = MeasurementStore(conn, Dataset.personal, writing=True)
            if request and google_auth.session_owner(request) != account["subject"]:
                raise HTTPException(401, "Sign in again")
            current = google_auth.load(config)
            if current.get("subject") != account["subject"] or not set(starts).issubset(
                current.get("permissions", [])
            ):
                raise HTTPException(403, "Google authorization changed")
            if store.profile.timezone != zone or checkpoint(store, digest) != before:
                raise HTTPException(409, "Sync or timezone changed. Retry.")
            return publish(store, digest, end, starts, batches)
    except (httpx.HTTPError, KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise HTTPException(502, "Google Health sync failed. No changes saved.") from error


@router.post("/sync")
def sync_fitbit(request: Request):
    google_auth.require_origin(request)
    if not google_auth.session_owner(request):
        raise HTTPException(401, "Google sign-in required")
    return sync(request=request)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Local operator sync for the pinned Personal account"
    )
    parser.add_argument("--backfill", action="store_true", help="Read 90 completed days")
    parser.add_argument("--weight-only", action="store_true", help="Only read weight samples")
    args = parser.parse_args()
    try:
        print(sync(backfill=args.backfill, weight_only=args.weight_only))
    except HTTPException as error:
        raise SystemExit(error.detail) from None
