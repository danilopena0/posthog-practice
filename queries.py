"""
queries.py -- reusable PostHog "pull" functions, extracted out of the
numbered scripts so they're importable from anywhere (another script, a
notebook, 06_analyze_trends.py) without dragging in argparse/print/CSV
side effects.

Pattern: every function here takes a PostHogClient and returns a plain
pandas DataFrame. Nothing in here prints, writes files, or parses CLI args
-- that's the numbered scripts' job. Once you have a DataFrame back, you're
done talking to PostHog; everything past that point is ordinary pandas.

The numbered scripts (01-05) are thin CLI wrappers around these functions:
argparse -> call a function here -> print a summary -> write ./out/*.

Endpoint references are documented in each function; see NOTES.md for the
underlying doc citations.
"""

from __future__ import annotations

import pandas as pd

from client import PostHogClient

# ---------------------------------------------------------------------------
# Taxonomy: event & property definitions
# ---------------------------------------------------------------------------


def event_definitions_df(client: PostHogClient) -> pd.DataFrame:
    """Full event taxonomy. GET /event_definitions/, paginated."""
    rows = list(client.get_paginated(client.project_path("/event_definitions/")))
    return pd.DataFrame(rows)


def property_definitions_df(client: PostHogClient, prop_type: str = "event") -> pd.DataFrame:
    """Property definitions for one type: 'event', 'person', 'group', or 'session'."""
    rows = list(
        client.get_paginated(
            client.project_path("/property_definitions/"),
            params={"type": prop_type},
        )
    )
    df = pd.DataFrame(rows)
    if not df.empty:
        df["property_type"] = prop_type
    return df


def all_property_definitions_df(client: PostHogClient) -> pd.DataFrame:
    """Event + person property definitions combined, tagged by property_type."""
    event_props = property_definitions_df(client, "event")
    person_props = property_definitions_df(client, "person")
    return pd.concat([event_props, person_props], ignore_index=True)


# ---------------------------------------------------------------------------
# Raw events (deprecated endpoint -- fine for exploration, not for export)
# ---------------------------------------------------------------------------


def raw_events_df(
    client: PostHogClient,
    event: str,
    after: str,
    before: str,
    limit: int = 1000,
) -> pd.DataFrame:
    """Raw events matching `event` in [after, before). GET /events/, paginated.

    `limit` is a safety cap on rows pulled, not a server-side page size --
    see NOTES.md on why this endpoint is deprecated for real export work.
    """
    params = {"event": event, "after": after, "before": before}
    rows = []
    for row in client.get_paginated(client.project_path("/events/"), params=params):
        rows.append(row)
        if len(rows) >= limit:
            break
    if not rows:
        return pd.DataFrame()
    return pd.json_normalize(rows, sep=".")


# ---------------------------------------------------------------------------
# HogQL
# ---------------------------------------------------------------------------


def run_hogql(client: PostHogClient, sql: str) -> pd.DataFrame:
    """Run a HogQL query via POST /query/ and return results as a DataFrame.

    Response shape is {"results": [[...], ...], "columns": ["a", "b", ...]}
    -- row-arrays plus a separate column list, not row-dicts.
    """
    body = {"query": {"kind": "HogQLQuery", "query": sql}}
    data = client.post(client.project_path("/query/"), json=body)
    columns = data.get("columns", [])
    results = data.get("results", [])
    return pd.DataFrame(results, columns=columns if columns else None)


def event_volume_by_day(client: PostHogClient, days: int = 30) -> pd.DataFrame:
    """Daily volume per event name over the last `days` days, via HogQL."""
    sql = f"""
        SELECT
            toStartOfDay(timestamp) AS day,
            event,
            count() AS volume
        FROM events
        WHERE timestamp >= now() - INTERVAL {int(days)} DAY
        GROUP BY day, event
        ORDER BY day
    """
    return run_hogql(client, sql)


def property_value_counts(
    client: PostHogClient,
    event: str,
    property_name: str,
    days: int = 30,
    limit: int = 20,
) -> pd.DataFrame:
    """Value distribution of one event property, e.g. channel or region."""
    sql = f"""
        SELECT
            properties.{property_name} AS value,
            count() AS volume
        FROM events
        WHERE event = '{event}'
          AND timestamp >= now() - INTERVAL {int(days)} DAY
        GROUP BY value
        ORDER BY volume DESC
        LIMIT {int(limit)}
    """
    return run_hogql(client, sql)


# ---------------------------------------------------------------------------
# Funnels
# ---------------------------------------------------------------------------


def funnel_conversion(
    client: PostHogClient,
    steps: list[str],
    date_from: str = "-30d",
    window_days: int = 14,
) -> pd.DataFrame:
    """Ad-hoc funnel via POST /query/ {"kind": "FunnelsQuery"} -- no saved
    Insight required. Returns one row per step with count and, since a
    funnel's steps are cumulative, conversion rate relative to step 1.
    """
    query = {
        "kind": "FunnelsQuery",
        "series": [{"kind": "EventsNode", "event": name, "name": name} for name in steps],
        "dateRange": {"date_from": date_from},
        "funnelsFilter": {"funnelWindowInterval": window_days, "funnelWindowIntervalUnit": "day"},
    }
    data = client.post(client.project_path("/query/"), json={"query": query})
    results = data.get("results", [])
    if not results:
        return pd.DataFrame(columns=["step", "count", "conversion_rate"])

    df = pd.DataFrame(
        [{"step": r.get("name", "?"), "count": r.get("count", 0)} for r in results]
    )
    first_count = df["count"].iloc[0] or 1
    df["conversion_rate"] = (df["count"] / first_count).round(4)
    return df
