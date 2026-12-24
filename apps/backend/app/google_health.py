"""Read reconciled Google Health data. This module never opens a database connection."""

import random
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException

from app.google_auth import health_access_token

ROOT = "https://health.googleapis.com/v4/users/me/dataTypes"
FAMILY = "users/me/dataSourceFamilies/all-sources"
LIMITS = {
    "steps": 90,
    "distance": 90,
    "total-calories": 14,
    "active-minutes": 14,
    "sleep": 14,
    "weight": 7,
}


def midnight(day: date) -> dict:
    return {
        "date": {"year": day.year, "month": day.month, "day": day.day},
        "time": {"hours": 0},
    }


class HealthReader:
    def __init__(self, client: httpx.Client, zone: str = "UTC"):
        self.zone = ZoneInfo(zone)
        self.client = client
        self.tokens: dict[str, str] = {}
        self.next_request = 0.0

    def request(self, metric: str, params: dict) -> dict:
        reconcile = metric in ("sleep", "weight")
        permission = metric if reconcile else "activity"
        operation = "reconcile" if reconcile else "dailyRollUp"
        url = f"{ROOT}/{metric}/dataPoints:{operation}"
        refreshed = False
        for attempt in range(4):
            if permission not in self.tokens:
                self.tokens[permission] = health_access_token(permission)
            headers = {"Authorization": "Bearer " + self.tokens[permission]}
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + 1
            try:
                if reconcile:
                    response = self.client.get(url, params=params, headers=headers)
                else:
                    response = self.client.post(url, json=params, headers=headers)
            except httpx.TransportError:
                if attempt == 3:
                    raise
            else:
                if response.status_code == 401 and not refreshed:
                    refreshed = True
                    del self.tokens[permission]
                    continue
                if response.status_code in (401, 403):
                    raise HTTPException(403, f"Review Google Health {permission} access")
                if response.status_code not in (429, 500, 502, 503, 504):
                    response.raise_for_status()
                    return response.json()
            if attempt < 3:
                time.sleep(2**attempt + random.random())
        raise HTTPException(503, "Google Health is busy. Retry sync later.")

    def utc_midnight(self, day: date) -> str:
        local = datetime.combine(day, datetime.min.time(), tzinfo=self.zone)
        return local.astimezone(UTC).isoformat().replace("+00:00", "Z")

    def points(self, metric: str, start: date, end: date) -> Iterator[dict]:
        """Read half-open local dates and exhaust each window before moving forward."""
        while start < end:
            stop = min(end, start + timedelta(days=LIMITS[metric]))
            params: dict = {"dataSourceFamily": FAMILY}
            if metric == "weight":
                lower = self.utc_midnight(start)
                upper = self.utc_midnight(stop)
                params["filter"] = (
                    f'weight.sample_time.physical_time >= "{lower}" AND '
                    f'weight.sample_time.physical_time < "{upper}"'
                )
                field = "dataPoints"
            elif metric == "sleep":
                params["filter"] = (
                    f'sleep.interval.civil_end_time >= "{start}" AND '
                    f'sleep.interval.civil_end_time < "{stop}"'
                )
                field = "dataPoints"
            else:
                params["range"] = {"start": midnight(start), "end": midnight(stop)}
                params["windowSizeDays"] = 1
                field = "rollupDataPoints"

            seen = set()
            while True:
                page = self.request(metric, params)
                yield from page.get(field, [])
                token = page.get("nextPageToken")
                if not token:
                    break
                if token in seen:
                    raise ValueError("Repeated Google page")
                seen.add(token)
                params["pageToken"] = token
            start = stop
