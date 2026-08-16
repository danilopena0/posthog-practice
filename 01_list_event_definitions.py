"""
01_list_event_definitions.py -- schema discovery: pull the full event
taxonomy via the Event Definitions endpoint.

GET /api/projects/:project_id/event_definitions/
Docs: https://posthog.com/docs/api/event-definitions
Scope required: event_definition:read
Paginated (limit/offset, `next` cursor -- handled by client.get_paginated).

For each event definition, PostHog returns (among other fields): name,
volume over the last 30 days, query usage over the last 30 days, and
last_seen_at / created_at timestamps. Exact field availability can vary
slightly by PostHog version -- this script prints whatever is present and
falls back to "n/a" for missing fields, so it's safe to run against an
unfamiliar instance.

This is a thin CLI wrapper -- the actual pull is
queries.event_definitions_df(), reusable from other scripts/notebooks.

Run: python 01_list_event_definitions.py
"""

from __future__ import annotations

import pandas as pd

from client import PostHogClient, ensure_out_dir
from queries import event_definitions_df

COLUMNS = ["name", "volume_30_day", "query_usage_30_day", "last_seen_at", "created_at"]


def main():
    client = PostHogClient()
    out_dir = ensure_out_dir()

    print(f"Pulling event definitions for project {client.project_id}...")
    df = event_definitions_df(client)
    print(f"Fetched {len(df)} event definitions.")

    if df.empty:
        print("No event definitions found. Run seed_dummy_data.py first if this is a fresh project.")
        return

    for col in COLUMNS:
        if col not in df.columns:
            df[col] = None
    view = df[COLUMNS].copy()
    view["volume_30_day"] = pd.to_numeric(view["volume_30_day"], errors="coerce").fillna(0)
    view = view.sort_values("volume_30_day", ascending=False)

    print("\nEvent taxonomy (sorted by 30-day volume):\n")
    print(view.to_string(index=False))

    out_path = f"{out_dir}/event_definitions.csv"
    df.to_csv(out_path, index=False)
    print(f"\nFull response ({len(df.columns)} columns) written to {out_path}")


if __name__ == "__main__":
    main()
