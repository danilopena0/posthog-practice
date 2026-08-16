"""
02_list_property_definitions.py -- pull property definitions (event AND
person properties) so you can see what's actually captured on each event
before writing any real queries.

GET /api/projects/:project_id/property_definitions/?type=event
GET /api/projects/:project_id/property_definitions/?type=person
Docs: https://posthog.com/docs/api/property-definitions
Scope required: property_definition:read
`type` param distinguishes event / person / group / session properties
(default "event"). Paginated same as event definitions.

Thin CLI wrapper around queries.all_property_definitions_df().

Run: python 02_list_property_definitions.py
"""

from __future__ import annotations

from client import PostHogClient, ensure_out_dir
from queries import all_property_definitions_df


def main():
    client = PostHogClient()
    out_dir = ensure_out_dir()

    print(f"Pulling property definitions for project {client.project_id}...")
    combined = all_property_definitions_df(client)

    if combined.empty:
        print("No property definitions found. Run seed_dummy_data.py first if this is a fresh project.")
        return

    for prop_type in combined["property_type"].unique():
        print(f"  {prop_type} properties: {(combined['property_type'] == prop_type).sum()}")

    display_cols = [c for c in ["name", "property_type", "is_numerical", "is_seen_on_filtered_events"] if c in combined.columns]
    print("\nProperty definitions:\n")
    print(combined[display_cols].sort_values(["property_type", "name"]).to_string(index=False))

    out_path = f"{out_dir}/property_definitions.csv"
    combined.to_csv(out_path, index=False)
    print(f"\nFull response written to {out_path}")

    # Flag likely free-text properties: non-numerical, not obviously an enum/id.
    if "is_numerical" in combined.columns:
        texty = combined[(combined["is_numerical"] == False)]  # noqa: E712
        print(
            f"\n{len(texty)} non-numerical properties -- check these for free-text "
            "fields (e.g. feedback/comment fields) before pulling at scale; "
            "they may carry PII."
        )


if __name__ == "__main__":
    main()
