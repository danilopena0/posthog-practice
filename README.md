# PostHog API exploration

Practice tooling for exploring the PostHog API. Not a production app — a
folder of numbered, standalone scripts to learn the PostHog API surface
against a free Cloud project of my own, structured so it's ready to point at
a different real instance later by just editing `.env`.

See [`NOTES.md`](./NOTES.md) for what the docs say each endpoint can do, and
for the two workstreams (survey/assessment, booking supply/demand) this is
ultimately in service of.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:
- `POSTHOG_HOST` / `POSTHOG_PROJECT_ID` / `POSTHOG_API_KEY` — from a free
  [PostHog Cloud](https://posthog.com) project. `POSTHOG_API_KEY` is a
  **personal API key** (Settings → Personal API keys), not the project key.
- `POSTHOG_PROJECT_API_KEY` / `POSTHOG_CAPTURE_HOST` — only needed for
  `seed_dummy_data.py`. `POSTHOG_PROJECT_API_KEY` is the **project API key**
  (Settings → Project → Project API Key) — a different credential.

Then seed some synthetic data and try the scripts in order:

```bash
python seed_dummy_data.py          # writes events into your own project
# wait a few minutes for PostHog to process definitions
python 01_list_event_definitions.py
python 02_list_property_definitions.py
python 03_pull_events.py --event assessment_completed --after 2026-08-01T00:00:00Z --before 2026-08-14T00:00:00Z
python 04_hogql_query.py --query-name aggregation
python 05_funnel_insight.py
```

Every script is standalone (`python 0N_....py`), prints a readable summary
to stdout, and writes pulled data to `./out/` (gitignored).

## Scripts

| Script | What it does |
|---|---|
| `client.py` | Shared wrapper: auth headers, base URL handling, pagination (`next` cursors), 429 backoff. Not runnable on its own. |
| `seed_dummy_data.py` | Captures synthetic events (`assessment_started/completed`, `availability_checked`, `booking_requested/confirmed`) into your own project so the other scripts have data to pull. |
| `01_list_event_definitions.py` | Pulls the full event taxonomy (name, 30-day volume, last seen) into a table sorted by volume. |
| `02_list_property_definitions.py` | Pulls event *and* person property definitions so you can see what's actually captured on each event; flags likely free-text fields. |
| `03_pull_events.py` | Pulls raw events filtered by event name + date range (`--event`, `--after`, `--before`), paginated. Docs mark this endpoint deprecated for export — see `NOTES.md`. |
| `04_hogql_query.py` | Runs a HogQL query via the Query API and returns a DataFrame; includes example queries for aggregation, filtering, and joins/window functions (`--query-name`). |
| `05_funnel_insight.py` | Defines and runs a 3-step funnel purely via the API (no UI step required) and prints per-step conversion. |

## Pointing at a different real instance

Swap the four values in `.env` (host, project id, personal API key, and —
only if you'll also be capturing test events there, which you probably
won't — the project key/capture host). Nothing else changes. Re-run
`01_`/`02_` first to see their real taxonomy before writing any real
queries; check `NOTES.md`'s `[VERIFY AGAINST REAL DATA]` items as you go.
