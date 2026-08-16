"""
05_funnel_insight.py -- demonstrate pulling/defining a funnel via the API.

Two ways to get a funnel out of PostHog's API, both documented here:

(a) Ad-hoc, no UI/saved-object involved: POST a FunnelsQuery straight to the
    query endpoint and read the conversion numbers back.
        POST /api/projects/:project_id/query/
        {"query": {"kind": "FunnelsQuery", ...}}
    Docs: https://posthog.com/docs/api/query, https://posthog.com/docs/api/queries
    This is queries.funnel_conversion() -- reusable, returns a DataFrame.

(b) Persisted/shareable: POST the *same* query object as the `query` field
    of an Insight, which saves it so it shows up in the PostHog UI /
    dashboards. This is optional -- (a) alone is enough for programmatic
    analysis.
        POST /api/projects/:project_id/insights/
        {"name": "...", "query": {"kind": "FunnelsQuery", ...}}
    Docs: https://posthog.com/docs/api/insights

So: funnels are fully definable via API -- the UI funnel builder
(https://posthog.com/docs/product-analytics/funnels) is a convenience, not a
prerequisite. This script exercises path (a) via queries.funnel_conversion();
flip SAVE_AS_INSIGHT to True to also try path (b) once you have
`insight:write` scope confirmed.

Run: python 05_funnel_insight.py
"""

from __future__ import annotations

from client import PostHogClient, ensure_out_dir
from queries import funnel_conversion

SAVE_AS_INSIGHT = False  # flip to True to also persist this as a UI Insight

# 3-step booking funnel: search/availability -> request -> confirm.
STEPS = ["availability_checked", "booking_requested", "booking_confirmed"]


def main():
    client = PostHogClient()
    out_dir = ensure_out_dir()

    print(f"Running ad-hoc FunnelsQuery via /query/ for steps: {' -> '.join(STEPS)}")
    df = funnel_conversion(client, STEPS)

    if df.empty:
        print(
            "\nNo funnel results. Either there's no matching event data yet "
            "(run seed_dummy_data.py and wait a few minutes) or the query "
            "shape needs adjusting for this PostHog version -- FunnelsQuery "
            "internals have changed across releases, confirm against a live "
            "instance."
        )
        return

    print("\nStep-by-step conversion:\n")
    print(df.to_string(index=False))

    out_path = f"{out_dir}/funnel_booking.csv"
    df.to_csv(out_path, index=False)
    print(f"\nWritten to {out_path}")

    if SAVE_AS_INSIGHT:
        print("\nSaving as a persisted Insight...")
        query = {
            "kind": "FunnelsQuery",
            "series": [{"kind": "EventsNode", "event": name, "name": name} for name in STEPS],
            "dateRange": {"date_from": "-30d"},
        }
        insight = client.post(
            client.project_path("/insights/"),
            json={"name": "Booking funnel (from 05_funnel_insight.py)", "query": query},
        )
        print(f"Created insight id={insight.get('id')} -- visible in the PostHog UI now.")


if __name__ == "__main__":
    main()
