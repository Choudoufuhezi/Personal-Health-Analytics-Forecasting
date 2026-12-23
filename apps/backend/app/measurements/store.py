"""Owner-scoped, append-only writes shared by manual entry and CSV import."""

from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Connection, func, select, update

from app.db import Dataset, check_identity
from app.measurements.models import Measurement, SavedMeasurement
from app.schema_v1 import body, metrics, profiles, records, runs, sources


class MeasurementStore:
    def __init__(self, conn: Connection, dataset: Dataset, *, writing: bool):
        check_identity(conn, dataset)
        self.conn = conn
        self.dataset = dataset
        # Serialize short local writes, including retries and competing edits.
        profile_query = select(profiles)
        if writing:
            profile_query = profile_query.with_for_update()
        self.profile = conn.execute(profile_query).mappings().one()
        self.owner = self.profile.user_id

    def source(self, key: str, kind: str) -> UUID:
        existing = self.conn.scalar(
            select(sources.c.id).where(sources.c.user_id == self.owner, sources.c.source_key == key)
        )
        if existing:
            return existing
        return self.conn.execute(
            sources.insert()
            .values(user_id=self.owner, source_key=key, kind=kind, label=key, priority=1)
            .returning(sources.c.id)
        ).scalar_one()

    def find_run(self, source_id: UUID, key: str) -> UUID | None:
        return self.conn.scalar(
            select(runs.c.id).where(
                runs.c.user_id == self.owner,
                runs.c.source_id == source_id,
                runs.c.request_key == key,
            )
        )

    def start_run(self, source_id: UUID, key: str) -> UUID:
        return self.conn.execute(
            runs.insert()
            .values(user_id=self.owner, source_id=source_id, request_key=key, status="running")
            .returning(runs.c.id)
        ).scalar_one()

    def finish_run(self, run_id: UUID, status: str = "complete") -> None:
        self.conn.execute(
            update(runs)
            .where(runs.c.id == run_id, runs.c.user_id == self.owner)
            # A host clock adjustment can move the wall clock behind the transaction start.
            .values(
                status=status,
                finished_at=func.greatest(runs.c.created_at, func.clock_timestamp()),
            )
        )

    def latest_revision(self, source_id: UUID, event_key: str):
        """Include tombstones so an old file cannot restore deleted measurements."""
        return self.conn.execute(
            select(records.c.operation, records.c.payload)
            .where(
                records.c.user_id == self.owner,
                records.c.source_id == source_id,
                records.c.kind == "body",
                records.c.event_key == event_key,
            )
            .order_by(records.c.revision.desc())
            .limit(1)
        ).first()

    def append(
        self,
        source_id: UUID,
        run_id: UUID,
        event_key: str,
        revision: int,
        data: Measurement | None,
        zone: str,
    ) -> UUID:
        record_id = uuid4()
        self.conn.execute(
            records.insert().values(
                id=record_id,
                user_id=self.owner,
                source_id=source_id,
                run_id=run_id,
                kind="body",
                event_key=event_key,
                revision=revision,
                zone=zone,
                operation="delete" if data is None else "upsert",
                payload=None if data is None else data.model_dump(mode="json"),
                quality="accepted",
            )
        )
        if data is not None:
            self.conn.execute(
                body.insert().values(
                    user_id=self.owner, record_id=record_id, **data.model_dump(exclude={"zone"})
                )
            )
        return record_id

    def _ranked_revisions(self):
        # The first revision's ID stays stable. Rank before filtering out tombstones.
        event = (records.c.source_id, records.c.event_key)
        return (
            select(
                records.c.id.label("record_id"),
                records.c.source_id,
                records.c.event_key,
                records.c.revision,
                records.c.zone,
                records.c.quality,
                func.first_value(records.c.id)
                .over(partition_by=event, order_by=records.c.revision)
                .label("id"),
                func.row_number()
                .over(partition_by=event, order_by=records.c.revision.desc())
                .label("rank"),
            )
            .where(records.c.user_id == self.owner, records.c.kind == "body")
            .subquery()
        )

    def current_query(self):
        """Join the newest revisions to typed observations, excluding deletions."""
        revisions = self._ranked_revisions()
        return (
            select(
                revisions,
                sources.c.source_key.label("source"),
                body.c.measured_at,
                body.c.methods,
                *(body.c[key] for key in metrics),
            )
            .join_from(revisions, body, body.c.record_id == revisions.c.record_id)
            .join(sources, sources.c.id == revisions.c.source_id)
            .where(revisions.c.rank == 1)
        )

    def get(self, measurement_id: UUID):
        current = self.current_query().subquery()
        row = (
            self.conn.execute(select(current).where(current.c.id == measurement_id))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Measurement not found")
        return row

    def list_current(self, limit: int, offset: int) -> list[SavedMeasurement]:
        current = self.current_query().subquery()
        query = (
            select(current)
            .order_by(current.c.measured_at.desc(), current.c.id)
            .limit(limit)
            .offset(offset)
        )
        return [self.response(row) for row in self.conn.execute(query).mappings()]

    def response(self, row) -> SavedMeasurement:
        bmi = None
        if row.weight_kg and self.profile.height_cm and not self.profile.hide_weight:
            height_m = self.profile.height_cm / 100
            bmi = (row.weight_kg / height_m**2).quantize(Decimal("0.01"))
        return SavedMeasurement(
            dataset=self.dataset,
            bmi=bmi,
            **{
                key: row[key]
                for key in SavedMeasurement.model_fields
                if key not in {"dataset", "bmi"}
            },
        )

    def create(self, data: Measurement, request_id: UUID) -> SavedMeasurement:
        source_id = self.source("manual", "manual")
        key = f"create:{request_id}"
        previous = self.find_run(source_id, key)
        if previous:
            original = self.conn.execute(
                select(records.c.id, records.c.payload).where(
                    records.c.run_id == previous, records.c.user_id == self.owner
                )
            ).one()
            if Measurement.model_validate(original.payload) != data:
                raise HTTPException(409, "Idempotency key already used with different data")
            return self.response(self.get(original.id))
        run_id = self.start_run(source_id, key)
        measurement_id = self.append(source_id, run_id, str(uuid4()), 1, data, data.zone)
        self.finish_run(run_id)
        return self.response(self.get(measurement_id))

    def revise(
        self, measurement_id: UUID, expected_revision: int, data: Measurement | None
    ) -> None:
        current = self.get(measurement_id)
        if current.revision != expected_revision:
            raise HTTPException(409, "Stale revision. Reload the measurement before editing.")
        key = f"revision:{measurement_id}:{expected_revision + 1}"
        run_id = self.start_run(current.source_id, key)
        self.append(
            current.source_id,
            run_id,
            current.event_key,
            expected_revision + 1,
            data,
            data.zone if data else current.zone,
        )
        self.finish_run(run_id)
