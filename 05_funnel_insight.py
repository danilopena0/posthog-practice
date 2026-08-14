"""
05_funnel_insight.py -- demonstrate pulling/defining a funnel via the API.

Two ways to get a funnel out of PostHog's API, both shown here:

(a) Ad-hoc, no UI/saved-object involved: POST a FunnelsQuery straight to the
    query endpoint and read the conversion numbers back.
        POST /api/projects/:project_id/query/
        {"query": {"kind": "FunnelsQuery", ...}}
    Docs: https://posthog.com/docs/api/query, https://posthog.com/docs/api/queries

(b) Persisted/shareable: POST the *same* query object as the `query` field
    of an Insight, which saves it so it shows up in the PostHog UI /
    dashboards. This is optional -- (a) alone is enough for programmatic
    analysis.
        POST /api/projects/:project_id/insights/
        {"name": "...", "query": {"kind": "FunnelsQuery", ...}}
    Docs: https://posthog.com/docs/api/insights

So: funnels are fully definable via API -- the UI funnel builder
(https://posthog.com/docs/product-analytics/funnels) is a convenience, not a
prerequisite. This script only exercises path (a); flip SAVE_AS_INSIGHT to
True to also try path (b) once you have `insight:write` scope confirmed.

Run: python 05_funnel_insight.py
"""

from __future__ import annotations

import json

from client import PostHogClient, ensure_out_dir

SAVE_AS_INSIGHT = False  # flip to True to also persist this as a UI Insight

# 3-step booking funnel: search/availability -> request -> confirm.
FUNNEL_QUERY = {
    "kind": "FunnelsQuery",
    "series": [
        {"kind": "EventsNode", "event": "availability_checked", "name": "availability_checked"},
        {"kind": "EventsNode", "event": "booking_requested", "name": "booking_requested"},
        {"kind": "EventsNode", "event": "booking_confirmed", "name": "booking_confirmed"},
    ],
    "dateRange": {"date_from": "-30d"},
    "funnelsFilter": {"funnelWindowInterval": 14, "funnelWindowIntervalUnit": "day"},
}


def main():
    client = PostHogClient()
    out_dir = ensure_out_dir()

    print("Running ad-hoc FunnelsQuery via /query/ (no saved Insight needed):")
    print(json.dumps(FUNNEL_QUERY, indent=2))

    data = client.post(client.project_path("/query/"), json={"query": FUNNEL_QUERY})
    results = data.get("results", [])

    if not results:
        print(
            "\nNo funnel results. Either there's no matching event data yet "
            "(run seed_dummy_data.py and wait a few minutes) or the query "
            "shape needs adjusting for this PostHog version -- FunnelsQuery "
            "internals have changed across releases, confirm against a live "
            "instance."
        )
        return

    print("\nStep-by-step conversion:\n")
    for step in results:
        name = step.get("name", "?")
        count = step.get("count", "?")
        print(f"  {name}: {count}")

    out_path = f"{out_dir}/funnel_booking.json"
    with open(out_path, "w") as f:
        json.dump(data, f, indent=2, default=str)
    print(f"\nFull response written to {out_path}")

    if SAVE_AS_INSIGHT:
        print("\nSaving as a persisted Insight...")
        insight = client.post(
            client.project_path("/insights/"),
            json={"name": "Booking funnel (from 05_funnel_insight.py)", "query": FUNNEL_QUERY},
        )
        print(f"Created insight id={insight.get('id')} -- visible in the PostHog UI now.")


if __name__ == "__main__":
    main()
