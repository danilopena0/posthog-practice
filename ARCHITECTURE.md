# How PostHog actually works underneath

`NOTES.md` records what the API can *do* (endpoints, scopes, rate limits).
This doc records the "why does it behave that way" learnings from exploring
it — PostHog's storage architecture and what it implies for how this repo's
scripts are written.

Doc cited: https://posthog.com/docs/self-host/architecture

## The stack isn't one database

| Store | Role |
|---|---|
| **ClickHouse** | Stores and serves the `events` table. Columnar OLAP database — this is what actually answers HogQL queries. |
| **PostgreSQL** | Ordinary relational store for app metadata: orgs, users, feature flag *definitions*, saved Insights/dashboards, permissions. Classic OLTP. |
| **Kafka** | Message bus between event capture and ClickHouse — ingestion is asynchronous, not a direct write. |
| **Redis/Valkey** | Caching/session state for the app itself. Not reachable via the API. |
| **S3** | Session recordings and export blobs. |

## Request flow

**Write path** (`seed_dummy_data.py`):
```
POST /batch  (project API key, ingestion host)
    → Kafka
    → ClickHouse (async — there's a real lag before events show up
      in event_definitions/property_definitions; the seed script's
      "wait a few minutes" note is this lag, not superstition)
```

**Read path** (everything else, `client.py` + `queries.py`):
```
you → HTTP POST /api/projects/:id/query/  {"query": {"kind": "HogQLQuery", ...}}
    → Django + Django REST Framework
        - validates the Bearer personal API key + its scopes
        - translates HogQL into real ClickHouse SQL
        - scopes the query to YOUR project only (ClickHouse's tables hold
          every customer's events; Django is the tenant boundary)
    → ClickHouse executes, returns rows
    → Django/DRF serializes to JSON: {"results": [[...]], "columns": [...]}
    → you get JSON over HTTP
```

You never get ClickHouse credentials, never see its wire protocol, and
never touch Django ORM (that only exists inside PostHog's own server
process, and only maps to the Postgres side — `Team.objects.filter(...)`
etc. — not to ClickHouse events, which is why PostHog built HogQL as its
own compiler instead of stretching the ORM to cover it). The HTTP+JSON API
is the *only* surface a Cloud customer is given, on purpose: it's what
enforces auth, scopes, and rate limits in front of a shared multi-tenant
ClickHouse cluster.

## Why ClickHouse specifically

Column store, not row store — a query only reads the columns it needs:

```
Row store (Postgres/Mongo): [event1: name,ts,distinct_id,properties] [event2: ...] ...
Column store (ClickHouse):  [name, name, name, ...] [ts, ts, ...] [properties.score, ...]
```

That one design choice explains most of what's distinctive about it:

- **Aggregations are fast** — `GROUP BY event` reads only the `event`
  column across millions of rows, ignoring everything else.
- **Compression is extreme** — a column of mostly-repeated event names
  compresses far better than row-interleaved data.
- **MergeTree** (the table engine behind `events`) stores data in sorted,
  immutable parts with a *sparse* index (~1 entry per 8000 rows) — built
  for scanning ranges (`WHERE timestamp > ...`) and aggregating, not for
  `WHERE id = X` point lookups the way a b-tree index is.
- **Effectively append-only** — updating/deleting individual rows is an
  expensive background rewrite, not a cheap in-place op. This is the actual
  mechanical reason events are treated as an immutable fact log rather than
  a PostHog convention.
- **Vectorized execution** — batches of column values get processed per
  CPU instruction (SIMD), which is most of why aggregation queries over
  millions of rows come back in milliseconds.

Concrete consequences already baked into this repo:

- `seed_dummy_data.py` batches capture calls (200 events/request) instead
  of posting one at a time — ClickHouse (via the Kafka buffer) wants large
  batched inserts; one-row-at-a-time writes fragment it into tiny parts.
- The deprecated `events/` endpoint (`03_pull_events.py`) forces row-by-row,
  offset-paginated retrieval — exactly what ClickHouse is *not* tuned for.
  HogQL aggregation (`04_hogql_query.py`) or a real Batch Export (one big
  sequential scan) plays to its strengths instead.
- `/query/` has its own rate limit (2400/hour) separate from general CRUD
  limits — protecting a shared ClickHouse cluster from arbitrary
  customer-written queries, which is also why it's documented as "not a
  supported export mechanism."

## `events` vs `persons`: log vs document

The one place PostHog's own data model has a genuine MongoDB-style mutable
document is **`persons`**, not `events`:

| | `events` | `persons` |
|---|---|---|
| Mutability | Immutable — never edited after capture | Mutable — properties get overwritten by later `$set` calls |
| Shape | Append-only fact log | Current-state document, keyed by person |
| HogQL access | `properties.x` | `person.properties.x` |
| Backing engine | ClickHouse | ClickHouse too, but modeled/queried as "latest state per person" |

Practical implication for the two workstreams this repo is scaffolded for:
a property belongs on the **event** if it's a frozen fact about what
happened (`score` on `assessment_completed`), and on the **person** if it's
"who this user currently is" (`plan_type`, `region`). Using a person
property to explain a past event's outcome is a common correctness bug —
the person property may have changed *after* the event happened.
