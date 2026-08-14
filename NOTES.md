# PostHog API exploration notes

Practice/exploration repo for learning the PostHog API surface against a
free Cloud project of my own, structured so it's easy to point at a real
production instance later. Findings below are pre-filled from PostHog's
docs; sections marked **[VERIFY AGAINST REAL DATA]** get filled in once this
runs against something with real traffic.

## Docs consulted

- https://posthog.com/docs/api — auth model, base URLs, rate limits
- https://posthog.com/docs/api/events — events list endpoint (deprecated for export)
- https://posthog.com/docs/api/event-definitions — event taxonomy endpoint
- https://posthog.com/docs/api/property-definitions — property taxonomy endpoint
- https://posthog.com/docs/api/capture — event ingestion endpoints
- https://posthog.com/docs/api/query — `/query/` HogQL execution endpoint
- https://posthog.com/docs/api/queries — query "kinds" (HogQLQuery, FunnelsQuery, TrendsQuery)
- https://posthog.com/docs/api/insights — saved Insights CRUD (funnels/trends as persisted objects)
- https://posthog.com/docs/hogql — HogQL overview ("a wrapper around ClickHouse SQL")
- https://posthog.com/docs/hogql/clickhouse-functions — supported function categories incl. window functions
- https://posthog.com/docs/product-analytics/funnels — UI funnel builder, for contrast with the API path

Some of these pages truncated mid-fetch (long docs, tool-side content
limits), so a few specifics below are marked as best-effort / to confirm
rather than directly quoted.

## Auth model

Two *different* credentials, easy to mix up:

- **Personal API key** — Bearer token, tied to a user, used for everything
  under `/api/projects/:project_id/...` (event/property definitions, events,
  query, insights). This is `POSTHOG_API_KEY` in `.env`.
- **Project API key** — used only for event *capture* (`/i/v0/e`, `/batch`),
  write-only, safe-ish to expose client-side. This is
  `POSTHOG_PROJECT_API_KEY`, used only by `seed_dummy_data.py`.
- (Also exist but unused here: Project Secret API Keys (beta, server-to-server,
  scoped per project) and OAuth (for apps other users install).)

If I later point this at a different real instance, its personal API key will be scoped to whatever
read permissions it's issued with — confirm which scopes are
actually granted (`event_definition:read`, `property_definition:read`,
`query:read`, `insight:read`, etc.) since a 403 on one script doesn't mean
the whole key is broken.

## Base URLs

| Purpose | US Cloud | EU Cloud |
|---|---|---|
| App / query API (private) | `https://us.posthog.com` | `https://eu.posthog.com` |
| Capture / ingestion (public) | `https://us.i.posthog.com` | `https://eu.i.posthog.com` |

Self-hosted instances use whatever domain that instance runs on. **[VERIFY AGAINST REAL DATA]**: which region/host a real target instance is on, and whether it's
Cloud or self-hosted.

## Pagination

List endpoints (`event_definitions/`, `property_definitions/`, `events/`)
use `limit`/`offset` query params and return a DRF-style envelope:
`{"results": [...], "next": <full URL or null>, "previous": ..., "count": ...}`.
`client.py`'s `get_paginated()` just follows `next` until it's null. I'm
treating this shape as confirmed from the docs' language around
limit/offset/count, but haven't seen a raw example response — **[VERIFY
AGAINST REAL DATA]**: confirm actual JSON shape on first real call, and
confirm whether `count` is exact or an estimate at scale.

## Rate limits

Per-tier limits documented at a high level:

| Endpoint class | Limit |
|---|---|
| Analytics endpoints | 240/min, 1200/hour |
| `events/values` | 60/min, 300/hour |
| Query endpoint (`/query/`) | 2400/hour |
| CRUD (create/read/update/delete) | 480/min, 4800/hour |
| Feature flag local evaluation | 600/min |
| Capture endpoints (public, POST-only) | not rate limited |

`client.py` backs off on 429s using the `Retry-After` header if present,
else exponential backoff (2^attempt seconds, 5 retries). **[VERIFY AGAINST REAL DATA]**: the exact header PostHog sends on a 429 (docs referenced
"headers and backoff" but the excerpt truncated before naming them) — patch
`client.py`'s `_request()` if it turns out to be something other than
`Retry-After`.

## Capabilities

**Can I get a full event + property taxonomy programmatically?**
Yes. `GET /event_definitions/` and `GET /property_definitions/?type=event|person`,
both paginated, both require only read scopes. This is `01_` and `02_`.
Property definitions endpoint also takes `type=group|session` for projects
using group analytics.

**Can I pull raw events with arbitrary property filters?**
Partially, and with a caveat. `GET /events/` supports `event`, `after`/`before`,
`distinct_id`/`person_id`, and an array-based `properties` filter — but
PostHog's docs explicitly call this endpoint **deprecated for data export**
("migrate to data pipeline batched exports ASAP"). It's fine for eyeballing
payloads (`03_pull_events.py`) but the docs steer real extraction work
toward either HogQL via `/query/` (arbitrary `WHERE`, any properties) or
Batch Exports (S3/BigQuery/etc., outside the scope of this repo).
**[VERIFY AGAINST REAL DATA]**: does a real target instance already have Batch Exports
configured? That may be a better source than either `/events/` or `/query/`
for anything at volume.

**What can HogQL do — joins? aggregations? window functions?**
- Aggregations: yes, standard `GROUP BY` + ClickHouse's aggregate function
  library.
- Joins: yes — `JOIN` is explicitly listed as supported SQL. Person
  properties are also reachable *without* an explicit join via
  `person.properties.x` shorthand on the `events` table; explicit joins
  against `persons`/`groups` tables are available when you need fields the
  shorthand doesn't expose.
- Window functions: yes — "Window functions" is listed as a supported
  ClickHouse function category (e.g. `lagInFrame`, `ROW_NUMBER`-equivalents).
  See `04_hogql_query.py`'s `QUERY_JOIN_WINDOW` example.
- Caveat: HogQL is "a wrapper around ClickHouse SQL" with deliberate tweaks
  to simplified property access and null handling — not guaranteed to be
  byte-for-byte ClickHouse semantics. **[VERIFY AGAINST REAL DATA]**: run the three
  example queries in `04_hogql_query.py` against the real instance and note
  any syntax/semantics surprises, especially around null handling and query
  performance at real event volume.

**Can funnels/trends be defined via API or only queried after UI creation?**
Fully definable via API, no UI step required. `POST /query/` with
`{"query": {"kind": "FunnelsQuery", ...}}` (or `TrendsQuery`) returns
results directly — this is "ad-hoc" and doesn't create anything visible in
the UI. If you *want* it visible/shareable/on a dashboard, `POST` the same
query object as the `query` field of `POST /insights/`, which persists it as
a saved Insight. So the UI funnel builder
(`/docs/product-analytics/funnels`) is a convenience for humans, not a
prerequisite for the API. See `05_funnel_insight.py`. **[VERIFY AGAINST REAL DATA]**: `FunnelsQuery`'s exact field names/shape can drift between PostHog
versions — confirm the `series`/`funnelsFilter` shape against a real
response (or an existing saved funnel, if any, via `GET
/insights/?filters={"insight":"FUNNELS"}`) before trusting results.

**What are the rate limits and pagination limits?**
See tables above. Notable hard caps: `/events/` offset pagination maxes out
at 50,000 and its default query window is only the last 24h unless `after`
is given; max query range on that endpoint is under 1 year. `/query/` has
no documented row cap beyond a default 100-row `LIMIT` (bump explicitly, up
to 50k) and is explicitly not an export mechanism — use keyset pagination on
`timestamp` (not `OFFSET`) for large HogQL pulls.

## Two workstreams

Mapping API capabilities to the actual work, framed as questions to answer
with real data later — each with the query I'd run first.

### Workstream 1: survey/assessment validation

- **Per-item assessment responses** — depends entirely on how a real
  deployment instruments it: one `assessment_completed` event with an `answers` array
  property, or a separate `assessment_question_answered` event per item?
  Find out by running `01_list_event_definitions.py` and grepping for
  `assessment` in the name, then `02_list_property_definitions.py` filtered
  to those event names to see what properties actually carry the response
  data.
  - First query: `SELECT event, count() FROM events WHERE event LIKE 'assessment%' GROUP BY event`
- **Completion funnels** — `05_funnel_insight.py`'s pattern, swapped to
  `assessment_started -> assessment_completed` (and any per-question step in
  between, if that's how it's instrumented).
- **Free-text fields** — `02_list_property_definitions.py` flags
  non-numerical properties for a manual look; anything that reads like open
  text (feedback/comments) needs a privacy check before pulling at volume —
  could be PII.
  - First query: `SELECT properties.<field> FROM events WHERE event = 'assessment_completed' AND properties.<field> IS NOT NULL LIMIT 20`

### Workstream 2: booking supply/demand

- **Booking + availability/search events** — identify exact event names via
  `01_list_event_definitions.py` (this repo's seed data uses
  `availability_checked`, `booking_requested`, `booking_confirmed` as
  placeholders for whatever a real deployment actually calls them).
- **Timestamps for temporal analysis** — HogQL's `toStartOfHour`/
  `toStartOfDay`/`toStartOfWeek` bucket timestamps for supply/demand time
  series; window functions (`lagInFrame`, per `04_hogql_query.py`'s
  `QUERY_JOIN_WINDOW`) compute time-between-events per user, e.g. time from
  availability check to confirmed booking.
  - First query:
    ```sql
    SELECT toStartOfDay(timestamp) AS day, event, count()
    FROM events
    WHERE event IN ('availability_checked', 'booking_requested', 'booking_confirmed')
    GROUP BY day, event
    ORDER BY day
    ```
