"""
seed_dummy_data.py -- capture synthetic events into YOUR OWN free PostHog
Cloud project, so the other scripts (01-05) have something real to pull
before pointing anything at a different real instance.

Uses the CAPTURE API, which is a different auth model from the rest of this
repo: a Project API Key (public-ish, write-only) posted to the ingestion
host, not the personal API key used against /api/projects/:id/...

Docs: https://posthog.com/docs/api/capture
  - Endpoints: POST /i/v0/e (single event) and POST /batch (many events)
  - Every event needs api_key, distinct_id, event; properties/timestamp are
    optional.
  - Capture endpoints are POST-only and are NOT subject to the rate limits
    documented for the query/CRUD APIs.

Simulates two workstreams' worth of taxonomy in one go:
  - assessment_started -> assessment_completed   (survey/assessment funnel)
  - availability_checked -> booking_requested -> booking_confirmed
    (booking supply/demand funnel)

Run: python seed_dummy_data.py [--users 40] [--days 14]
"""

from __future__ import annotations

import argparse
import os
import random
import uuid
from datetime import datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

FREE_TEXT_SAMPLES = [
    "Booking was easy but the confirmation email was confusing.",
    "Wish there were more evening slots available.",
    "Great experience overall, would recommend.",
    "The assessment took longer than I expected.",
    "Not enough context on what each question was for.",
]


def _require_env(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise SystemExit(f"Missing required env var {name}. Check your .env.")
    return val


def build_batch(n_users: int, days: int) -> list[dict]:
    now = datetime.now(timezone.utc)
    events: list[dict] = []

    for _ in range(n_users):
        distinct_id = str(uuid.uuid4())
        start = now - timedelta(
            days=random.uniform(0, days),
            hours=random.uniform(0, 23),
        )
        t = start

        def emit(event: str, properties: dict | None = None, dt: datetime | None = None):
            events.append(
                {
                    "event": event,
                    "distinct_id": distinct_id,
                    "properties": {"$lib": "seed-script", **(properties or {})},
                    "timestamp": (dt or t).isoformat(),
                }
            )

        # --- Workstream 1: assessment funnel ---
        emit("assessment_started", {"assessment_id": random.choice(["A1", "A2", "A3"])})
        if random.random() < 0.75:  # drop-off
            t += timedelta(minutes=random.uniform(1, 8))
            score = random.randint(40, 100)
            emit(
                "assessment_completed",
                {
                    "assessment_id": random.choice(["A1", "A2", "A3"]),
                    "score": score,
                    "duration_seconds": random.randint(60, 600),
                    "feedback_text": random.choice(FREE_TEXT_SAMPLES),
                },
            )

        # --- Workstream 2: booking supply/demand funnel ---
        t += timedelta(minutes=random.uniform(1, 30))
        emit(
            "availability_checked",
            {"region": random.choice(["us-east", "us-west", "eu-west"]), "slots_found": random.randint(0, 12)},
        )
        if random.random() < 0.55:
            t += timedelta(minutes=random.uniform(1, 15))
            emit("booking_requested", {"channel": random.choice(["web", "mobile", "phone"])})
            if random.random() < 0.8:
                t += timedelta(minutes=random.uniform(1, 5))
                emit(
                    "booking_confirmed",
                    {"channel": random.choice(["web", "mobile", "phone"]), "value_usd": round(random.uniform(20, 300), 2)},
                )

    return events


def send_batch(events: list[dict]) -> None:
    api_key = _require_env("POSTHOG_PROJECT_API_KEY")
    capture_host = os.environ.get("POSTHOG_CAPTURE_HOST", "https://us.i.posthog.com").rstrip("/")

    chunk_size = 200
    for i in range(0, len(events), chunk_size):
        chunk = events[i : i + chunk_size]
        resp = requests.post(
            f"{capture_host}/batch/",
            json={"api_key": api_key, "batch": chunk},
            timeout=30,
        )
        resp.raise_for_status()
        print(f"  sent {len(chunk)} events ({i + len(chunk)}/{len(events)})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", type=int, default=40, help="number of synthetic users/sessions")
    parser.add_argument("--days", type=int, default=14, help="spread events over the last N days")
    args = parser.parse_args()

    print(f"Building synthetic events for {args.users} users over the last {args.days} days...")
    events = build_batch(args.users, args.days)
    print(f"Generated {len(events)} events. Sending to capture API...")
    send_batch(events)
    print(
        "\nDone. PostHog needs a bit of time to process ingested events into "
        "event/property definitions -- wait a few minutes before running "
        "01_list_event_definitions.py / 02_list_property_definitions.py."
    )


if __name__ == "__main__":
    main()
