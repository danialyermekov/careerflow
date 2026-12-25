# CareerFlow architecture

One FastAPI process serves the API and the built React app from the same origin. Scheduled GitHub Actions jobs fill the database; the web server mostly reads it. A separate repository, [careerflow-cli](https://github.com/danialyermekov/careerflow-cli), is a client of the public API.

```text
 hh.kz · hh.ru · freehire · Himalayas · Remote OK            Google / GitHub sign-in
            │ nightly                                               │
   GitHub Actions ── ingestion/ ──► Postgres (Supabase) ◄── application/ ◄── api/ ◄── browser, CLI, MCP clients
            │ weekly / daily              ▲                         │
            └── Telegram digest, reminders, courses        Gemini / Claude (optional)
```

## Layers of the backend

| Folder | What lives there | May import |
| --- | --- | --- |
| `api/` | Routes, request and response models, identity, error envelopes | `application`, `infrastructure`, `core` |
| `application/` | Use cases: ranking, market views, profession pages, learning plans, applications, Telegram bot, MCP tools | `domain`, `infrastructure`, `core` |
| `domain/` | Rules without I/O: ranking weights, skill names and synonyms, cities and levels, chat topics | the standard library |
| `infrastructure/` | Tables (`tables.py`), queries (`*_store.py`), guest sessions, model providers, resume parsing, artifact loading | `core`, `domain`, the skill patterns of `ingestion/classify.py` |
| `ingestion/` | Collectors, the rules that classify a posting, daily snapshots, courses, digest and link cards | `domain`, `infrastructure`, `application` |
| `core/` | Settings, request limits, logging, public errors | nothing above it |

`main.py` composes them. The table is a convention, no test enforces it. There is one persistence implementation, so there are no repository interfaces.

## Where the numbers come from

1. **Collection** (`ingestion/run.py`, nightly). Each source maps its API to one `Vacancy` shape (`record.py`). `classify.py` takes the profession from the title by rules and skills from the text with a pattern dictionary; `eligibility.py` decides whether a posting of another market is open to the reader's country. A vacancy no source lists any more is removed 90 days later.
2. **Snapshots** (`history.py`, `analytics.py`). Open and new counts per day, profession or language, and skill (`vacancy_days` keeps a row per profession and day, the skills inside), salaries, formats and employers go to daily and weekly tables, which outlive the postings.
3. **Market views** (`market_history.py`, `market_vacancies.py`, `junior_market.py`, `market_analytics.py`). Built from those tables and cached in memory. `data_version.py` drops the caches when the collector writes something new, not on a timer.
4. **Ranking** (`recommendations.py`, `domain/ranking.py`). A profession with at least 25 current vacancies is scored by skill fit (0.85) and the square root of its share of vacancies (0.15). The older route through model artifacts in `backend/models` answers only while there is no collected data. [ranking-evaluation.md](ranking-evaluation.md) says how the ranking was checked.

## Requests worth knowing

- **Recommendation:** profile → `RecommendationService` → market profiles → ranking, missing skills, courses → a guest session in memory, or history in Postgres for a signed-in user.
- **Assistant:** the owner's own key goes straight to the provider and is never stored. The free preview reserves its allowance in Postgres first and returns it if the provider fails. Model names are in `core/settings.py`.
- **Pages:** `api/routes/site.py` serves HTML built in advance for each public address and language and writes the current numbers into it (`seo_summary.py`), so a page is readable before JavaScript runs.
- **MCP:** `/mcp` (`application/mcp_service.py`) answers with the tools described in `mcp_catalog.py` and written in `mcp_tools.py`, all read-only and without sign-in.

## Limits to keep in mind

- **One process.** Guest sessions, rate limits and market caches live in memory, so a second worker or replica would split them.
- **512 MB** on the free Render plan. Heavy libraries are imported when first needed; `WARM_UP_ON_START=true` loads what the first visitor would wait for in a background thread.
- **Database connections** come from a small pool with timeouts (`use_web_limits`), because the Supabase session pooler has few places.
- `/health` does not touch the database; `/ready` does.

## The contract with the CLI

The CLI is released separately and stays installed on people's machines. `tests/test_cli_contract.py` lists the fields it reads. Tables that both sides keep (professions, languages and their other names, cities, currency rates) are fixed in `tests/contracts/market_rules.json`, the same file in both repositories: change it in both.

## Changing the database

Schema changes are Alembic revisions in `backend/migrations`; the server never creates or migrates tables. `scripts/db_report.py` prints table sizes, unused indexes and slow queries of a given database, read-only.
