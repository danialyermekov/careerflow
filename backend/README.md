# CareerFlow backend

FastAPI service behind [careerflow.live](https://careerflow.live): ranking, market data, learning plans, accounts and the assistant. It also serves the built React app from the same origin. Setup, tests and deployment are in the [root README](../README.md); layers and request flows are in [docs/architecture.md](../docs/architecture.md).

## Layout

| Folder | Responsibility |
| --- | --- |
| `api/` | routes and Pydantic request/response schemas |
| `application/` | ranking (`market_profiles.py`), market history and vacancy lists, learning plans, assistant tools, course lookup |
| `domain/` | deterministic rules: skills taxonomy, roadmap order, posting freshness and junior detection |
| `infrastructure/` | PostgreSQL connection (`database.py`), tables (`tables.py`) and queries (`*_store.py`), LLM providers (`llm.py`), course catalog, guest sessions, preview quotas |
| `ingestion/` | daily vacancy collection, classification and history |
| `core/` | typed settings, logging, request limits |
| `migrations/` | Alembic schema versions for the `careerflow` schema |
| `data/` | hand-picked free courses (`free_courses.json`), course catalog (`all_courses.csv`, ~41,700 courses), learning plans (`learning/sql.json`, `learning/python.json`), 2023 fallback demand data |
| `models/` | precomputed artifacts for the fallback ranking |
| `scripts/` | ranking evaluation, learning-source checks, demand precomputation, benchmark |

## Ranking

Profiles are rebuilt at most once an hour from vacancies of the last 30 days. Every profession with at least 25 vacancies is ranked by skill fit (0.85) and the square root of its vacancy share (0.15). Skill fit weights each skill by the share of vacancies that require it, so missing SQL costs more than missing Kafka. If the vacancy table cannot be read, a fallback ranks the original seven professions with TF-IDF skill similarity and demand precomputed from 2023 data (`scripts/precompute_demand.py`).

`POST /recommendation/progress-impact` reuses the same ranking (`rank_live_profiles`) to show how skills marked in the learning plan change coverage, ready vacancies and rank; the saved result is not changed.

`scripts/evaluate_ranking.py --db` checks the ranking on labelled profiles; the daily job publishes its report as a workflow artifact. See [docs/ranking-evaluation.md](../docs/ranking-evaluation.md).

## Vacancy collection

`ingestion/` collects current vacancies once a day into `careerflow.vacancies` and the daily counts into `careerflow.vacancy_days`: a row per market, day and profession, with the counts per skill inside.

- **Sources** (`ingestion/sources/`): `hh` (IT vacancies in Kazakhstan and Russia from the hh API, with CareerFlow's approved application; needs `HH_ACCESS_TOKEN` and `HH_CONTACT_EMAIL`, otherwise skipped), `freehire` (tech postings for Kazakhstan, remote and on-site, shown with the maintainer's permission), `himalayas` and `remoteok` (remote jobs open to Kazakhstan). The last three need no key. hh's terms: every posting links to hh.kz or hh.ru, postings closed on hh are deleted on the next full run, and single hh postings are never sent to the AI assistant's model or to Telegram (`domain.postings.RESTRICTED_SOURCES`); counts include them. Himalayas and Remote OK require a visible credit and a link back to the job wherever it is shown; Himalayas also forbids passing jobs to other boards.
- **A failing source**: the others are stored and the run ends with an error. The postings the source listed last time stay open for up to three days, so a broken night is not shown as a fall of the market. An empty or partial answer of hh counts as a failure too: closed postings are deleted only after a full read.
- **Classification** (`ingestion/classify.py`): the title decides the profession or drops the posting. Skills are matched in the title, tags and description; lines under "Nice to have" / «Будет плюсом» go to `nice_skills`, which never count as missing.
- **Languages** (`domain/languages.py`): Backend Developer and Software Engineer postings are also counted as Java, Python, Go, C#, PHP or C++ developers, from the title or, when it names no technology, from the only language among the skills. Sums over all professions leave these rows out.
- **Storage:** upsert by `(source, source_id)`, keeping `first_seen_at`; rows unseen for 90 days are deleted, while daily counts stay.
- **Schedule:** [`collect-vacancies.yml`](../.github/workflows/collect-vacancies.yml) runs at 22:50 UTC (GitHub often starts it a few hours late) with the `DATABASE_URL` repository secret.
- **Dry run without a database:** `uv run --locked python -m ingestion.run --dry-run` prints what each source returned and how it was classified.
- **Adding a source:** a module with `NAME`, `fetch()` and `parse()`, registered in `ingestion/run.py`.

## Courses and learning plans

Each skill gets up to three courses per site language, stored in `careerflow.skill_courses`.

- **Free courses, weekly** (`ingestion/free_courses.py`, [workflow](../.github/workflows/refresh-courses.yml)). Sources, in order of preference: the hand-picked list in `data/free_courses.json` (CS50, Full Stack Open, Kaggle Learn, Hexlet free courses, Yandex handbooks and others), Stepik's public API (free, public, active courses rated 4.3+ by 10+ reviewers, or 4.0+ with 1,000+ learners, or taken by 3,000+ learners), Microsoft Learn's public catalog in English and Russian (titles about the skill, not about a Microsoft product) and Coursera's public catalog (university and DeepLearning.AI courses, free to audit, guided projects excluded). For a catalog source the skill must open or close the title. The reader's language comes first, and within it one course from each source before a second from any; Kazakh readers fall back to Russian, then English; Russian readers to English. Hand-picked links that answer 404 or 410, or redirect up to a catalog page, are dropped. `python -m ingestion.free_courses --dry-run` prints the choice without writing.
- **Catalog fallback** (`data/all_courses.csv`, ~41,700 courses, mostly paid Udemy). Used for skills with no free course and for skills that appear between weekly runs (`ingestion/courses.py` adds them daily without overwriting free ones). A course matches when its title or topic names the skill as a whole word; ambiguous names (C, R, Go, 1C) need context listed in `SEARCH_TERMS` in `infrastructure/ml/course_finder.py`. Catalog prices and ratings are not verified.

Course filters on the site keep the stored free course when it passes them and use the catalog otherwise.

Learning plans with free materials and practice tasks live in `data/learning/<skill>.json` (SQL and Python). `scripts/learning_sources.py` checks that every link still answers.

## Application tracker

Signed-in users record the vacancies they applied to (`api/routes/applications.py`, tables from migration `0010_job_applications`).

- `POST /applications` takes a collected posting (`source`, `source_id`) or one typed in (`title`, optional `company` and `url`). Title, company, link and required skills are copied, because postings leave `vacancies` once closed. Tracking the same posting twice returns the first entry.
- `PATCH /applications/{id}` changes `status` (`applied`, `interview`, `offer`, `rejected`, `no_response`), the rejection `reason` (`skills`, `experience`, `english`, `other`, `unknown`) or the note; every new status is kept in `job_application_events`.
- `GET /applications` returns the list and a summary: counts per status, how many reached an interview or an offer, the share that got an answer, and the skills rejected postings required that the latest analysis does not list (`application/job_applications.py`). Rejections put down to experience, English or another reason are left out of that comparison.
- Rows belong to the user and are deleted with the account. Notes are never sent to the AI assistant or logged.

### Reminders in Telegram

A user links a Telegram chat from the tracker page (migration `0011_telegram_links`):

1. `POST /telegram/link` returns a bot link with a one-time code. Only the code's SHA-256 is stored, and it expires after 15 minutes.
2. In the bot, `/start link-<code>` links the chat. A chat belongs to one account, and an account to one chat. `/unlink` or `DELETE /telegram/link` removes the link.

`.github/workflows/telegram-reminders.yml` runs `ingestion/telegram_reminders.py` daily. It asks about every application that has been `applied` or `interview` for a week with no change, once per status and at most 3 per chat a day (`application/application_reminders.py`). The buttons set the next status through the webhook, and only for applications of the account the chat is linked to. "Still waiting" changes nothing.

A chat that blocked the bot is unlinked. The messages carry titles and companies, never notes; the job log prints counts only.

## Maintainer scripts

Run from `backend/` with the server's database credentials, never browser credentials:

- `usage_report.py --days 7`: how many visitors reached each step (anonymous usage events);
- `usage_report.py --days 7 --telegram`: send the same aggregated summary to the maintainer's Telegram chat;
- `feedback_manage.py`, `feedback_export.py`: moderate and export feedback;
- `archive_sqlite.py`: read-only snapshot of the legacy SQLite history.

### Weekly usage report in Telegram

[`.github/workflows/weekly-usage-report.yml`](../.github/workflows/weekly-usage-report.yml) runs every Monday at 05:37 UTC and sends `usage_report.py --days 7 --telegram` to the chat in `TELEGRAM_ADMIN_CHAT_ID` using the existing `TELEGRAM_BOT_TOKEN` repository secret.

- Only aggregated counts are included (unique visitors per funnel step, page views, top details) — never visitor IDs.
- If `TELEGRAM_ADMIN_CHAT_ID` or `TELEGRAM_BOT_TOKEN` is not configured, the script prints that there is nothing to do and exits with code 0.
- To enable it, add the `TELEGRAM_ADMIN_CHAT_ID` repository secret in GitHub (**Settings → Secrets and variables → Actions**). Send any message to `@careerflow_live_bot` first so the bot can message you, and get your numeric chat ID via `@userinfobot` (or from `telegram_subscriptions.chat_id` if you already follow a digest).
