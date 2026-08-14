"""
04_hogql_query.py -- run a HogQL query via the Query API and return results
as a pandas DataFrame.

POST /api/projects/:project_id/query/
Docs: https://posthog.com/docs/api/query, https://posthog.com/docs/hogql
Scope required: query:read
Body shape: {"query": {"kind": "HogQLQuery", "query": "<sql>"}}
Response shape: {"results": [[...], ...], "columns": ["a", "b", ...], ...}

HogQL is "a wrapper around ClickHouse SQL" -- see NOTES.md "Capabilities"
section for what's confirmed to work (JOIN, GROUP BY, window functions,
implicit person-property access) vs. what to double check on a real
instance (exact null-handling tweaks, performance at scale).

This endpoint is NOT rate-limited like a typical CRUD endpoint but IS capped
at 2400/hour per docs, and is explicitly "not a supported export mechanism"
-- fine for exploration/dashboards, not for bulk extraction.

Run: python 04_hogql_query.py [--query-name aggregation]
"""

from __future__ import annotations

import argparse

import pandas as pd

from client import PostHogClient, ensure_out_dir

# --- Example HogQL queries, kept here as documentation of the syntax -------

# 1. Aggregation: event volume over the last 14 days, most frequent first.
QUERY_AGGREGATION = """
SELECT
    event,
    count() AS volume
FROM events
WHERE timestamp >= now() - INTERVAL 14 DAY
GROUP BY event
ORDER BY volume DESC
LIMIT 20
"""

# 2. Filtering on event properties + implicit person-property access.
#    HogQL exposes the current event's person as `person.properties.x`
#    without an explicit JOIN -- PostHog resolves it under the hood.
QUERY_FILTERING = """
SELECT
    distinct_id,
    properties.assessment_id AS assessment_id,
    properties.score AS score,
    person.properties.email AS person_email
FROM events
WHERE event = 'assessment_completed'
  AND timestamp >= now() - INTERVAL 30 DAY
ORDER BY timestamp DESC
LIMIT 50
"""

# 3. Explicit JOIN + window function: time from availability_checked to the
#    next booking_confirmed for the same user, using an explicit self-join
#    over the events table (persons table can also be joined explicitly via
#    `JOIN persons ON persons.id = events.person_id` if you need person
#    fields not exposed by the `person.properties.x` shorthand).
QUERY_JOIN_WINDOW = """
SELECT
    distinct_id,
    event,
    timestamp,
    lagInFrame(timestamp) OVER (
        PARTITION BY distinct_id ORDER BY timestamp
    ) AS prev_event_ts,
    timestamp - lagInFrame(timestamp) OVER (
        PARTITION BY distinct_id ORDER BY timestamp
    ) AS seconds_since_prev
FROM events
WHERE event IN ('availability_checked', 'booking_requested', 'booking_confirmed')
  AND timestamp >= now() - INTERVAL 30 DAY
ORDER BY distinct_id, timestamp
LIMIT 200
"""

EXAMPLES = {
    "aggregation": QUERY_AGGREGATION,
    "filtering": QUERY_FILTERING,
    "join_window": QUERY_JOIN_WINDOW,
}


def run_hogql(client: PostHogClient, sql: str) -> pd.DataFrame:
    body = {"query": {"kind": "HogQLQuery", "query": sql}}
    data = client.post(client.project_path("/query/"), json=body)
    columns = data.get("columns", [])
    results = data.get("results", [])
    return pd.DataFrame(results, columns=columns if columns else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--query-name",
        choices=list(EXAMPLES.keys()),
        default="aggregation",
        help="which example query to run",
    )
    args = parser.parse_args()

    client = PostHogClient()
    out_dir = ensure_out_dir()

    sql = EXAMPLES[args.query_name]
    print(f"Running HogQL query '{args.query_name}':\n{sql}")
    df = run_hogql(client, sql)

    print(f"\n{len(df)} rows returned.\n")
    print(df.to_string(index=False))

    out_path = f"{out_dir}/hogql_{args.query_name}.csv"
    df.to_csv(out_path, index=False)
    print(f"\nWritten to {out_path}")


if __name__ == "__main__":
    main()
