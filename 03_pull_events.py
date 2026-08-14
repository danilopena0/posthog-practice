"""
03_pull_events.py -- pull raw events filtered by event name and date range.

GET /api/projects/:project_id/events/
Docs: https://posthog.com/docs/api/events
Scope required: query:read

IMPORTANT: PostHog's docs mark this endpoint as DEPRECATED for data-export
use cases ("If you're using the events API to export data, you need to
migrate to data pipeline batched exports ASAP"). It's kept here because it's
the fastest way to eyeball raw event payloads while learning the schema.
For anything resembling a real extract, prefer 04_hogql_query.py (the
/query/ endpoint) or ask about Batch Exports for a real deployment.

Known limits (per docs): offset pagination capped at 50,000; default date
window is the last 24h unless `after` is given; max query range under 1
year.

Run:
  python 03_pull_events.py --event assessment_completed \
      --after 2026-08-01T00:00:00Z --before 2026-08-14T00:00:00Z
"""

from __future__ import annotations

import argparse

import pandas as pd

from client import PostHogClient, ensure_out_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, help="event name to filter on")
    parser.add_argument("--after", required=True, help="ISO8601 start, e.g. 2026-08-01T00:00:00Z")
    parser.add_argument("--before", required=True, help="ISO8601 end, e.g. 2026-08-14T00:00:00Z")
    parser.add_argument("--limit", type=int, default=1000, help="max events to pull (safety cap)")
    args = parser.parse_args()

    client = PostHogClient()
    out_dir = ensure_out_dir()

    print(f"Pulling '{args.event}' events from {args.after} to {args.before}...")
    params = {"event": args.event, "after": args.after, "before": args.before}
    rows = []
    for row in client.get_paginated(client.project_path("/events/"), params=params):
        rows.append(row)
        if len(rows) >= args.limit:
            print(f"Hit safety cap of {args.limit} rows, stopping pagination.")
            break

    print(f"Fetched {len(rows)} events.")
    if not rows:
        print("No matching events. Check the event name against 01_list_event_definitions.py output.")
        return

    df = pd.json_normalize(rows, sep=".")
    preview_cols = [c for c in ["id", "event", "timestamp", "distinct_id"] if c in df.columns]
    print("\nPreview:\n")
    print(df[preview_cols].head(20).to_string(index=False))

    safe_event = args.event.replace("/", "_")
    out_path = f"{out_dir}/events_{safe_event}.csv"
    df.to_csv(out_path, index=False)
    print(f"\nFull data ({len(df.columns)} columns, incl. flattened properties.*) written to {out_path}")


if __name__ == "__main__":
    main()
