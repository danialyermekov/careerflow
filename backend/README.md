# CareerFlow API

A backend for ranking supported IT career directions from a student's profile, skills and historical market signals. Roadmaps use deterministic skill-gap rules; an optional LLM advisor helps discuss the results.

---

##  Key Features

*   **Career Ranking**: Ranks every profession with at least 25 vacancies collected in the last 30 days by skill fit (weight 0.85) and the square root of its vacancy share (0.15); see `application/market_profiles.py`. The final match score is not a probability of career success.
*   **Skill Assessment**: Compares the user's skills with each profession's profile: the share of its current vacancies that require each skill.
*   **Fallback model**: when the vacancy table cannot be read, TF-IDF skill similarity and **LightGBM** demand estimates from the checked-in 2023 weekly snapshot rank the original seven professions.
*   **Personalized Roadmaps & Courses**: Automatically generates tailored learning roadmaps and curates course recommendations to cover skill gaps.
*   **Optional AI Advisor**: Production offers a three-message Gemini Free Preview; **Anthropic Claude and Google Gemini** BYOK chat use a user-provided key held in browser memory. Core recommendations require no AI key.
*   **Private Accounts and Guest Mode**: Supabase Auth verifies Google/GitHub OAuth identities; Supabase PostgreSQL stores private history and roadmap progress. Guest and Guided Demo results use temporary process-local state.
*   **Public Feedback**: Supports private submissions, consent-based moderation, published feature requests and authenticated voting.
*   **FastAPI Backend**: Provides validated API routes, health/readiness checks and same-origin React serving. Guest state and basic request limits currently require a single worker/replica.

---

##  Project Structure

```text
backend/
├── data/
│   ├── all_courses.csv       # Course catalog; freshness and currency unverified
│   └── vacancy_data.csv      # Historical 2023 weekly vacancy observations
├── models/                   # Serialized ML models, vectorizers, and JSON data
│   ├── demand_model_params.json
│   ├── tfidf_vectorizer.joblib
│   └── ...                   # Preprocessors, taxonomy data, etc.
├── api/                      # HTTP, auth dependencies and separate transport schemas
│   ├── routes/               # recommendations, ai, community, site
│   └── schemas/              # requests.py and responses.py
├── application/              # Recommendation use case, lazy per-app Runtime, AI preview
├── domain/                   # Pure ranking, roadmap, taxonomy and chat policy
├── infrastructure/
│   ├── ml/                   # Artifact loading/preparation, features and inference
│   ├── database.py           # SQLAlchemy Core persistence
│   ├── ai_trial_store.py     # PostgreSQL preview quota reservations
│   ├── guest_sessions.py     # Process-local temporary recommendations
│   ├── llm.py                # External Claude/Gemini integrations
│   └── resume_parser.py      # PDF/TXT extraction
├── core/                     # Settings, derived paths, errors, safe logging and limits
├── tests/                    # Pytest test cases validating API limits & logic
│   ├── test_api.py
│   └── test_recommendations.py
├── utils/                    # Utility scripts (type checking, conversions)
├── migrations/               # Alembic schema revisions
├── alembic.ini
├── .env.example              # Backend configuration template
├── main.py                   # Composition root: create_app() and main:app
├── pyproject.toml            # Project dependencies and configurations
├── uv.lock                   # Locked backend dependencies
```

See [architecture](../docs/architecture.md) for the dependency graph and request flows. All deployment settings are typed in `core/settings.py`; `core/config.py` contains derived artifact paths. Environment variables override `.env`, including `${VAR}` interpolation, without mutating the process environment. `MODELS_DIR`, `DATA_DIR` and `FRONTEND_BUILD_DIR` can override deployment paths; restart after changing runtime settings.

---

##  Prerequisites & Dependencies

The backend requires **Python >=3.11,<3.14**, as specified in [pyproject.toml](pyproject.toml). Production and CI use Python 3.12. Use `uv` with the committed [uv.lock](uv.lock); the separate research modules have their own Python requirements.

**Core Libraries:**
*   [FastAPI](https://fastapi.tiangolo.com/) & [Uvicorn](https://www.uvicorn.org/) for building the REST API
*   [LightGBM](https://lightgbm.readthedocs.io/) for the historical demand model
*   [Scikit-learn](https://scikit-learn.org/) for NLP (TF-IDF) and preprocessing pipelines
*   [Google Gen AI SDK](https://github.com/googleapis/python-genai) and [Anthropic SDK](https://github.com/anthropics/anthropic-sdk-python) for the optional LLM integrations
*   [Pandas](https://pandas.pydata.org/) for data manipulation and alignment
*   SQLAlchemy Core, psycopg 3 and Alembic for Supabase PostgreSQL persistence and migrations

---

##  Installation & Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/danialyermekov/careerflow.git
   cd careerflow/backend
   ```

2. **Install locked dependencies:**
   ```bash
   uv sync --locked --extra dev
   ```
   `uv` reuses the project environment; manual activation is unnecessary.

3. **Configure a disposable development Supabase project and migrate it:**
   Follow [development configuration](../README.md#development-configuration) and the [checked migration example](../README.md#safe-local-migrations) in the root README. Create `.env` from [.env.example](.env.example) only if it does not already exist. `DATABASE_URL`, `SUPABASE_URL` and the public Auth key must refer to your development project, never production. Migrations reference `auth.users`; a bare PostgreSQL database is not sufficient. Startup does not create tables.

4. **Optional AI assistant:**
   Gemini Free Preview is enabled on production with up to three lifetime messages per verified account; local installations default to disabled. Its server key is `GEMINI_DEMO_API_KEY`, with `API_KEY` as a legacy fallback **for Preview only**. BYOK never falls back to server keys, and no owner Anthropic key is required.

   In the frontend AI assistant panel, select Claude or Gemini, enter a key, and select **Use key** for the currently loaded page. **Remove key** disables BYOK immediately. The frontend keeps credentials only in memory until a full refresh or page close, and sends `X-LLM-Provider` and `X-LLM-API-Key` exclusively to `/chat`, `/chat/stream`, and `/voice/transcribe`. The backend uses short-lived SDK clients and does not persist BYOK keys. Voice transcription is Gemini-only. Missing BYOK credentials return 400; provider errors are sanitized, including SSE failures. Operational failures log the operation and exception type, excluding provider exception text and credentials. See [AI Advisor](../README.md#ai-advisor) for the full flow, quotas and security limits.

---

##  Running the Application

**Start the Development Server:**
To run the FastAPI server, use Uvicorn running `main:app`.
```bash
uv run --locked uvicorn main:app --reload --host 127.0.0.1 --port 8000
```
The interactive Swagger API documentation will be available at: [http://localhost:8000/docs](http://localhost:8000/docs)

**Running Tests:**
From `backend/`, run unit/API tests without the separate running-server recommendation tests:
```bash
uv run --locked --extra dev python -m pytest --ignore=tests/test_recommendations.py
uv run --locked python -m ruff check .
uv run --locked python -m pyright
```

`tests/test_recommendations.py` sends guest requests to a running development backend; `CAREERFLOW_TEST_API_URL` defaults to `http://localhost:8000`. PostgreSQL integration tests require explicit `CAREERFLOW_TEST_POSTGRES=1` and a disposable database. Never run these against production. See [Testing](../README.md#testing) for frontend and CI checks.

---

##  API Endpoints

### `GET /health`
*   **Description**: Basic health check to confirm the service is live.
*   **Response**: `{"status": "ok"}`

### `GET /ready`
*   **Description**: Queries required PostgreSQL tables and checks Supabase Auth configuration. It does not compare the Alembic revision.
*   **Response**: `{"status": "ready"}` when these checks succeed.

### `POST /recommend`
*   **Description**: Evaluates a `StudentProfile` payload and returns the recommended IT profession, skill gap roadmap, course recommendations, and initiates an LLM session context.
*   **Payload Example**: `{"skills": ["Python", "SQL"], "lang": "en"}`. Other fields sent by older clients (GPA, study field, self-ratings) are ignored.
*   **Response**: A detailed JSON object including `top_profession`, `final_scores`, skill analytics, course roadmaps, and a generated `session_id`.
*   **Identity**: Requires a verified `Authorization: Bearer` token or a random `X-Guest-Token`; session operations enforce ownership. Private history requires authentication.

### `POST /chat`
*   **Description**: Engage with the AI career advisor using a previously generated `session_id`. The advisor provides natural-language guidance informed by the student's exact learning gaps and recommended courses.
*   **Payload**: Requires the provider/key headers above, `session_id`, `history` (array of prior message objects), and the user's current `message`.

### `GET /ai/preview` and `POST /ai/preview`
*   **Description**: Reads the server-managed Gemini allowance or submits a consented preview question about an owned recommendation. Both endpoints require a verified Supabase access token (HTTP 401 for guests). Lifetime account allowances are tracked in PostgreSQL and shared with Guided Demo.

### `POST /vacancies/matches`
*   **Description**: Vacancies of one profession seen in the last 30 days that a resident of Kazakhstan can apply to, matched against the user's skills: `ready` (at most one required skill missing) and `almost` (two or three).
*   **Also returns**: `market`, the profession's most requested skills with their share of vacancies, the number of vacancies requiring each (`vacancies`) and, for skills the user lacks, the vacancies where it is the only missing one (`unlocks`); and `breakdown`, the same vacancies counted by seniority (`junior`, `middle`, `senior`, `lead`, `unknown`), by place (`country`, `remote`) and by source.

### `GET /market/history`
*   **Description**: Daily history of the open vacancies a resident of Kazakhstan can apply to, read from `careerflow.vacancy_daily`. Query: optional `profession`, `days` from 7 to 30 (default 30).
*   **Response**: `series` (open and new vacancies per day; `reconstructed` marks days filled in from stored vacancies, whose counts are low and whose `new` is not meaningful), `counted_since` (first day counted on the day itself), `professions` (open on the last day, change since the first day, daily series), `skills` (share of open vacancies requiring each skill on the last day and its change) and `snapshot` (vacancies open on the latest collected day, split into located in the country and remote, and by source). Cached for 30 minutes per query.

See the root [API endpoint table](../README.md#api-endpoints) for streaming, resume parsing, courses, history, progress, accounts, public feedback and roadmap routes.

---

##  Under the Hood (Machine Learning)

*   **Demand Service**: Reads `models/demand_scores_by_week.json`, precomputed for every 2023 week by `scripts/precompute_demand.py` (LightGBM trained on bundled 2023 vacancy observations, saved preprocessing and selected features). Calendar dates are mapped to 2023 weeks; this is not a live market feed. After changing the vacancy data or demand model, regenerate the table with `uv run --extra train python scripts/precompute_demand.py`; `tests/test_demand_table.py` fails until you do.
*   **Skill Matcher & Course Finder**: Uses TF-IDF/cosine skill similarity and deterministic gap/roadmap rules, then looks up courses in `data/all_courses.csv` (a static catalog of about 41,700 courses). A course matches when its title or catalog topic names the skill as a whole word; ambiguous names (C, R, Go, 1C, SOC) need context, listed in `SEARCH_TERMS` in `infrastructure/ml/course_finder.py`. Descriptions are not searched, and a skill with no matching course gets none rather than a loose match. Language and some price handling are heuristic; price, availability and rating freshness are unverified.

The exact weighting formula, dataset provenance, saved experiment metrics and limitations are documented in the root [README](../README.md#recommendation-pipeline).

## Vacancy collection

`ingestion/` collects current vacancies once a day into `careerflow.vacancies` (migrations `0004_vacancies`, `0005_vacancy_nice_skills`). The recommendation ranking, the roadmap, the results page and the assistant all read it. Profiles are rebuilt in each server process at most once an hour.

* **Sources:** one module each in `ingestion/sources/`, mapping the source's API to the shared `Vacancy` shape (`ingestion/record.py`).
  * `himalayas`: remote jobs open to residents of each country in `ingestion.run.COUNTRIES` (currently `KZ`), worldwide jobs included. No key.
  * `remoteok`: the latest ~100 remote jobs. No key.
  * `freehire`: tech postings freehire.me lists for each country, remote and on-site (Kazakhstan: ~3,800, about 2,000 in our professions), read one category at a time because paging one long list repeats postings. Public API, no key; the maintainer allowed CareerFlow to show its postings. Jobs freehire took from Himalayas or Remote OK are skipped.
  * Himalayas and Remote OK require a visible credit and a link to the job on their site wherever a job is shown; Himalayas also forbids passing jobs to other boards or Google Jobs. See the module docstrings.
* **Classification** (`ingestion/classify.py`): the job title decides which of the seven professions a posting belongs to, or drops it; skills are matched in the title, tags and description against canonical names. Description lines under a heading such as "Nice to have" or "Будет плюсом", or saying "is a plus", go to `nice_skills`; company sections ("About us", "What we offer") are skipped. Nice-to-have skills never count as missing in matches or in the market shares.
* **Storage:** upsert by `(source, source_id)`, keeping `first_seen_at`; rows not seen for 90 days are deleted.
* **Schedule:** `.github/workflows/collect-vacancies.yml` runs daily at 02:30 UTC and on demand, with the `DATABASE_URL` repository secret.
* **Try it locally without a database:** `uv run python -m ingestion.run --dry-run` prints how many postings each source returned and how they were classified.
* **Adding a source** (e.g. hh.ru): add a module with `NAME`, `fetch()` and `parse()`, and register it in `ingestion/run.py`.

## Evaluation tools

The latency benchmark (`evaluate_speed.py`) and the weight optimizer (`optimize_weights.py`) measured and tuned the four-signal ranking that included the profile classifier. They were removed with the classifier and remain available at the [`v1.1-diploma`](https://github.com/danialyermekov/careerflow/tree/v1.1-diploma) tag.
