"""Translate Google calendar totals and session records to Trajectory units."""

from datetime import UTC, date, datetime
from decimal import Decimal

from app.google_health import HealthReader

ACTIVITY = {
    "steps": "steps",
    "distance": "distance",
    "total-calories": "totalCalories",
    "active-minutes": "activeMinutes",
}


def activity_days(reader: HealthReader, start: date, end: date) -> dict[str, dict]:
    by_date: dict[str, dict] = {}
    for metric, field in ACTIVITY.items():
        for point in reader.points(metric, start, end):
            day = date(**point["civilStartTime"]["date"])
            if not start <= day < end:
                raise ValueError("Activity day outside request")
            if not point.get(field):
                continue
            if field == "activeMinutes":
                levels = point[field].get("activeMinutesRollupByActivityLevel", [])
                levels.sort(key=lambda level: level["activityLevel"])
            parts = by_date.setdefault(day.isoformat(), {})
            if metric in parts and parts[metric] != point:
                raise ValueError("Conflicting daily totals")
            parts[metric] = point
    return by_date


def activity_values(key: str, parts: dict) -> dict:
    values: dict = {"local_date": date.fromisoformat(key)}
    if "steps" in parts:
        values["steps"] = int(parts["steps"]["steps"]["countSum"])
    if "distance" in parts:
        mm = int(parts["distance"]["distance"]["millimetersSum"])
        values["distance_m"] = Decimal(mm) / 1000
    if "total-calories" in parts:
        values["energy_kcal"] = Decimal(str(parts["total-calories"]["totalCalories"]["kcalSum"]))
    if "active-minutes" in parts:
        levels = parts["active-minutes"]["activeMinutes"]["activeMinutesRollupByActivityLevel"]
        # Elapsed moderate and vigorous time, never weighted zone minutes.
        minutes = [
            int(row["activeMinutesSum"])
            for row in levels
            if row["activityLevel"] in ("MODERATE", "VIGOROUS")
        ]
        if minutes:
            values["active_seconds"] = sum(minutes) * 60
    return values


def sleep_sessions(reader: HealthReader, start: date, end: date) -> dict[str, dict]:
    sessions: dict[str, dict] = {}
    for point in reader.points("sleep", start, end):
        key = point["dataPointName"]
        if not key or (key in sessions and sessions[key] != point):
            raise ValueError("Missing or conflicting sleep identity")
        sessions[key] = point
    return sessions


def instant(value: str) -> datetime:
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        raise ValueError("Missing timestamp offset")
    return timestamp.astimezone(UTC)


def weight_samples(reader: HealthReader, start: date, end: date) -> dict[str, dict]:
    samples: dict[str, dict] = {}
    for point in reader.points("weight", start, end):
        key = point["dataPointName"]
        weight = point["weight"]
        timestamp = weight["sampleTime"]["physicalTime"]
        day = instant(timestamp).astimezone(reader.zone).date()
        if not start <= day < end:
            raise ValueError("Weight outside request")
        # Do not retain free-text notes or device metadata.
        sample = {"physicalTime": timestamp, "weightGrams": weight["weightGrams"]}
        if (
            not isinstance(key, str)
            or not key.strip()
            or (key in samples and samples[key] != sample)
        ):
            raise ValueError("Missing or conflicting weight identity")
        samples[key] = sample
    return samples


def weight_values(sample: dict) -> dict:
    grams = Decimal(str(sample["weightGrams"]))
    if not grams.is_finite() or not 0 < grams <= 1_000_000:
        raise ValueError("Invalid weight")
    kg = (grams / 1000).quantize(Decimal("0.001"))
    if kg == 0:
        raise ValueError("Weight below storage precision")
    return {
        "measured_at": instant(sample["physicalTime"]),
        "weight_kg": kg,
        "methods": {"weight_kg": "measured"},
    }


def sleep_values(point: dict) -> dict:
    sleep = point["sleep"]
    interval = sleep["interval"]
    minutes = sleep.get("summary", {}).get("minutesAsleep")
    return {
        "started_at": instant(interval["startTime"]),
        "ended_at": instant(interval["endTime"]),
        "asleep_seconds": None if minutes is None else int(minutes) * 60,
    }
