<p align="center">
  <img src="assets/careerflow-logo.svg" alt="CareerFlow" width="360">
</p>

<p align="center">
  <img src="docs/screenshots/demo.gif" alt="Demo: open vacancies by day in Kazakhstan, Russia and remote, the market of Russia, vacancies that match your skills and those one to three skills away, marking a skill in the learning plan, solving a Python task in the browser" width="960">
</p>

<p align="center">
  <b>Which IT profession fits your skills — measured against vacancies open to Kazakhstan today.</b><br>
  IT job market of Kazakhstan and Russia, counted daily. Free, no sign-up, no API key.<br>
  No ads and no third-party trackers, only anonymous visit statistics.<br>
  <a href="https://careerflow.live">careerflow.live</a> ·
  <a href="https://careerflow.live/market">Job market</a> ·
  <a href="https://careerflow.live/learn">SQL practice</a> ·
  <a href="https://careerflow.live/learn/python">Python practice</a> ·
  <a href="https://careerflow.live/roadmap">Roadmap</a> ·
  <a href="https://github.com/danialyermekov/careerflow-cli">MCP server, Agent Skill and CLI</a>
</p>

<p align="center">
  <a href="https://github.com/danialyermekov/careerflow/actions/workflows/ci.yml"><img alt="Release checks" src="https://github.com/danialyermekov/careerflow/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
</p>

CareerFlow compares the skills you list with the IT vacancies a resident of Kazakhstan can apply to, in an office in Kazakhstan or remotely. It ranks 20 professions by how well you fit them and how many vacancies they have, shows which skills are missing and which vacancies you can apply to now, and builds a learning plan with courses and practice. The [job market](https://careerflow.live/market) covers Kazakhstan and Russia. The site works in Russian, Kazakh and English, is free, and needs no sign-up or API key.

## What it does

- **Ranking.** You choose the market, Kazakhstan or Russia; the ranking, the vacancies and the learning plan come from it. Every profession with at least 25 vacancies in the last 30 days is ranked by skill fit (weight 0.85) and the square root of its share of vacancies (0.15). Each number on the page has a "how it's calculated" note.
- **Skill gaps and vacancies.** For each profession: the skills its vacancies require, which of them you have, the skill that would unlock the most vacancies, and vacancies you can apply to now or with one to three more skills.
- **Job market.** [`/market`](https://careerflow.live/market) counts open vacancies every day by profession and skill for Kazakhstan or Russia (a country switch, or `?country=ru`), with filters for place (in the country or remote), level, city and work format, and lists the vacancies with links to the originals. The profession pages, the ranking and the Telegram digest cover both markets.
- **Profession pages.** [`/professions`](https://careerflow.live/professions) gives each of the 20 professions its own page for Kazakhstan or Russia: open vacancies by day, the skills they ask for, the monthly salary median and middle half where at least five open postings state one in a currency, the same by level from junior to lead, and the postings themselves. Java, Python, Go, C#, PHP and C++ developers have pages too: these postings are part of Backend Developer and Software Engineer, and one that names two languages counts under both.
- **Skill pages.** [`/skills`](https://careerflow.live/skills) lists 59 skills by how many open vacancies ask for each. A skill's page shows its vacancies by day, the professions that ask for it and how often, the skills asked for along with it, stated salaries in total and by level, who is hiring, and the vacancies. `/market?skill=react.js` filters the market's list by a skill.
- **City pages.** [`/cities`](https://careerflow.live/cities) has 20 cities of Kazakhstan and 21 of Russia. A city's page shows its vacancies by day, who is wanted, which skills are asked for, office or remote, stated salaries next to the median of the whole country, who is hiring, and the vacancies. Pages of cities, skills and languages with fewer than 10 open vacancies stay out of the sitemap and ask search engines not to list them.
- **Salaries.** [`/salaries`](https://careerflow.live/salaries) puts what open vacancies state on one page: the median and the middle half of every profession for any level, the skills of the best-paid vacancies and the cities. Only salaries in the market's own currency count, from at least five vacancies (30 for a skill).
- **Learning plan.** Missing skills grouped by topic, in a suggested order, with up to three free courses per skill in your language (refreshed weekly), filtered by language, price, platform, certificate and level. Progress is saved for signed-in users.
- **Closer to this role.** Skills you mark as learned are counted again with the same formula: key skills, covered demand, vacancies you could apply to and the profession's rank, before and after. Signed-in users also see what changed since their previous result.
- **SQL and Python practice.** [`/learn`](https://careerflow.live/learn) and [`/learn/python`](https://careerflow.live/learn/python): 12 topics each, free lessons, tasks checked right in the browser (26 in SQL, 24 in Python), some of the kind asked at interviews. SQL runs on [sql.js](https://sql.js.org), Python on [Pyodide](https://pyodide.org) in a web worker with a time limit; code never leaves the page.
- **AI assistant (optional).** Three free Gemini questions after sign-in, or your own Claude or Gemini key kept in the browser. The assistant answers from your results and can look up vacancies and courses. Nothing else needs an AI key.
- **Telegram bot.** `/now` or the name of a profession answers with its market as of today. "Follow in Telegram" on a profession's market view opens the bot; every Monday it sends one market card in the site's style (open now, in Kazakhstan, remote and for juniors, open vacancies by day once five days are counted, the skills asked for most with their weekly change, the stated salary and the week's new postings; an HTML page photographed by headless Chromium from the `digest` extra), followed by that profession's open vacancies and their change, how many are in Kazakhstan, remote and open to juniors, the stated salary when enough postings give one, the skills asked for most and those rising, and the newest postings and junior postings with links. `/stop` unsubscribes. Off until `TELEGRAM_BOT_TOKEN` is set.
- **Accounts.** Google or GitHub sign-in through Supabase saves history and progress. Guests get the same results without saving.
- **MCP server, Agent Skill and CLI.** [`/tools`](https://careerflow.live/tools) shows how to connect them. [careerflow-cli](https://github.com/danialyermekov/careerflow-cli) gives the same market data to AI agents (Claude, Cursor, Codex) and to the terminal: vacancy search, skill match, salaries and comparisons. No API key. In Claude Code: `claude mcp add --scope user careerflow -- uvx --from "careerflow-cli[mcp]" careerflow mcp`. The CLI signs in with a device code confirmed on [`/cli`](https://careerflow.live/cli); [`tests/test_cli_contract.py`](backend/tests/test_cli_contract.py) keeps the API fields it reads.

| Results | Market | Learning plan |
| --- | --- | --- |
| ![Results](docs/screenshots/results-overview-desktop.png) | ![Market](docs/screenshots/market-desktop.png) | ![Learning plan](docs/screenshots/plan-desktop.png) |
| **Home** | **Profession page** | **Python practice** |
| ![Home](docs/screenshots/landing-desktop.png) | ![Profession page](docs/screenshots/profession-desktop.png) | ![Python practice](docs/screenshots/practice-desktop.png) |

## How the data is collected

1. Every night (22:50 UTC, 03:50 in Almaty) a [GitHub Actions job](.github/workflows/collect-vacancies.yml) fetches tech vacancies from [hh.kz](https://hh.kz) and [hh.ru](https://hh.ru) (through the hh API), [freehire.me](https://freehire.me), [Himalayas](https://himalayas.app) and [Remote OK](https://remoteok.com). The markets it collects are set by the `COLLECT_COUNTRIES` repository variable (`KZ,RU`). Every posting of hh's search is counted; up to 6,000 new ones a run are read in full for their skills, the rest take skills from the search snippet until a later run reads them.
2. For each market it keeps those a resident of that country can apply to (in the country, remote worldwide, or remote with the country listed), assigns a profession from the title by rules and extracts required and nice-to-have skills with a pattern dictionary ([`backend/ingestion`](backend/ingestion)). Reposts of one company and title count once.
3. Daily counts per profession, language and skill go to a history table, so the market page and trends survive the 90-day purge of raw vacancies.
4. Profession profiles (the share of vacancies requiring each skill) are rebuilt from the last 30 days.

The [weekly Telegram digest](.github/workflows/telegram-digest.yml) runs on Mondays after the collection; each run also registers the bot's webhook and sets its description, short description and commands in Russian (the default), English and Kazakh from `PROFILE` in `application/telegram_bot.py`.

Courses are refreshed weekly by a [separate job](.github/workflows/refresh-courses.yml): for each skill it picks up to three free courses, in the reader's language first, from a hand-picked list, Stepik, Microsoft Learn and Coursera, and drops dead links. Skills with no free course keep a course from the older catalog, marked with its price.

The numbers describe these sources, not the whole labour market. Roles whose postings name few technical skills, such as product or project managers, have thinner profiles.

## Tech stack

| Layer | Tools |
| --- | --- |
| Backend | Python 3.12, FastAPI, SQLAlchemy Core, Alembic, Pydantic |
| Data | Supabase PostgreSQL, daily ingestion in GitHub Actions |
| Frontend | React 18, Vite, CSS Modules, sql.js, Pyodide |
| Auth | Supabase Auth (Google, GitHub) |
| AI | Gemini (free preview), Claude or Gemini with the user's key |
| Quality | pytest, Ruff, Pyright, Vitest, ESLint; [Release checks](.github/workflows/ci.yml) on every pull request |
| Hosting | One Docker container on Render (Frankfurt), deployed after checks pass on `main` |

The backend is layered (`api` → `application` → `domain`, with `infrastructure` for storage and integrations); see [docs/architecture.md](docs/architecture.md).

## Repository layout

```text
backend/        FastAPI app, ingestion jobs, migrations, tests
  api/            routes and request/response schemas
  application/    ranking, market history, learning plans, assistant tools
  domain/         deterministic rules: skills taxonomy, roadmap, postings
  infrastructure/ database, LLM providers, course catalog, guest sessions
  ingestion/      vacancy sources, classification, daily history, weekly free courses
  data/           hand-picked free courses (free_courses.json), course catalog, learning plans (learning/sql.json, python.json)
frontend/       React app; scripts/ prerenders public pages for search engines
ml/             research notebooks from the first version (not used at runtime)
docs/           architecture, ranking evaluation, screenshots
render.yaml     Render service; Dockerfile builds frontend and backend into one image
```

## Running locally

You need Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 22.13 or newer and a **separate development Supabase project** (migrations reference `auth.users`). Never point local runs or tests at production.

```bash
git clone https://github.com/danialyermekov/careerflow.git
cd careerflow
cp backend/.env.example backend/.env      # fill in your development project
cp frontend/.env.example frontend/.env    # REACT_APP_API_URL=http://localhost:8000

cd backend
uv sync --locked --extra dev
uv run --locked alembic upgrade head      # development database only
uv run --locked uvicorn main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm start                                 # http://localhost:3000
```

To fill the database with vacancies, run `uv run --locked python -m ingestion.run` from `backend/`. Or build everything as in production with `docker compose --env-file frontend/.env up --build` and open http://localhost:8000.

<details>
<summary>Environment variables</summary>

| Variable | Where | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | backend | Supabase PostgreSQL URL with `sslmode=require` |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | backend | token verification |
| `SUPABASE_SECRET_KEY` | backend, optional | deleting a user's account |
| `CORS_ORIGINS` | backend | e.g. `http://localhost:3000` |
| `GEMINI_DEMO_ENABLED`, `GEMINI_DEMO_API_KEY`, `GEMINI_DEMO_MODEL` | backend, optional | free assistant preview |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` | backend and the `telegram-digest` workflow, optional | weekly Telegram digest; the webhook secret is derived from the token |
| `REACT_APP_API_URL` | frontend | backend URL for `npm start`; empty in the container |
| `REACT_APP_SUPABASE_URL`, `REACT_APP_SUPABASE_PUBLISHABLE_KEY` | frontend | public Supabase values |

`REACT_APP_*` values are public in the built site: never put secrets there. Neither `.env` file is committed.
</details>

## Tests

```bash
cd backend && uv run --locked --extra dev python -m pytest --ignore=tests/test_recommendations.py
cd backend && uv run --locked --extra dev python -m ruff check . && uv run --locked --extra dev python -m pyright
cd frontend && npm run lint && npm test && npm run build
```

`e2e/` runs the built site in Chromium and the released CLI against the server on a throwaway local Postgres; [e2e/conftest.py](e2e/conftest.py) shows how to start it.

`tests/test_recommendations.py` sends requests to a running backend (`CAREERFLOW_TEST_API_URL`, default `http://localhost:8000`). PostgreSQL integration tests run only with `CAREERFLOW_TEST_POSTGRES` set to a disposable database. CI runs all of the above plus a Docker build with a `/health` check.

`cd backend && uv run python -m scripts.db_report` shows table sizes, yearly growth, unused indexes, connections and the slowest queries of the database in `DATABASE_URL`. It only reads.

## API

Interactive docs are at `/docs` on a running backend. The main routes:

| Route | Purpose |
| --- | --- |
| `POST /recommend` | rank professions for a profile, with gaps, plan and courses |
| `GET /recommendation/{id}/state`, `PUT …/progress`, `PUT …/course-filters` | restore a result and save progress |
| `GET /recommendation/history` | signed-in user's past results |
| `POST /vacancies/matches` | vacancies of a profession matched against the user's skills |
| `GET /market/history`, `GET /market/vacancies` | daily market counts and the open vacancies behind them |
| `GET /market/salaries` | monthly salaries stated in a profession's open postings, per currency |
| `GET /market/skill/courses` | up to three free courses for a skill in the language asked for |
| `GET /market/skills`, `GET /market/skill` | how many open postings ask for each skill; one skill by profession, level, salary, day and the skills asked for with it |
| `GET /market/cities`, `GET /market/city` | how many open postings each city has; one city by profession, skill, work format, level, salary and day |
| `GET /market/salaries/overview` | stated monthly salaries side by side: professions and levels, skills, cities |
| `POST /recommendation/progress-impact` | recalculate fit, vacancies and rank with skills marked as learned |
| `GET /learning-plans/{skill}` | topics, free materials and practice tasks (`sql`, `python`) |
| `POST /parse-resume` | extract skills and the job title from a résumé (PDF, DOCX or text); the file is not kept |
| `POST /ai/preview`, `POST /chat/stream` | free preview and own-key assistant |
| `GET /api/roadmap`, `GET /api/feedback`, `POST /feedback` | public roadmap and feedback |
| `POST /cli/auth/start`, `POST /cli/auth/poll`, `GET /cli/auth/tokens`, `POST /cli/auth/logout` | device-code sign-in and tokens for careerflow-cli |
| `GET /health`, `GET /ready` | liveness and database readiness |

## Deployment

Production runs as one Docker web service on Render's free plan, described by [`render.yaml`](render.yaml). A merge to `main` runs the release checks; Render builds and deploys that commit only after they pass. Secrets are entered in the Render dashboard (`sync: false`), never committed. On the free plan the service sleeps after about 15 idle minutes; [a scheduled ping](.github/workflows/keep-alive.yml) keeps it warm. Guest results live in memory, so the site recalculates them from the profile kept in the browser after a restart.

## Limitations

- Professions come from title rules and skills from a pattern dictionary; anything outside them is not counted.
- Ranking weights are set by hand and checked on labelled profiles ([docs/ranking-evaluation.md](docs/ranking-evaluation.md)); they are not validated against real hiring outcomes.
- Only about half of postings state a level, so the entry-level filter is an approximation.
- Résumé parsing has no OCR for scanned PDFs.
- Coursera courses are shown as free to audit; Coursera's catalog API does not say whether a particular course still offers audit.

## History

CareerFlow started in spring 2026 as a team project by Danial Yermekov, [Nurbek Seiilbek](https://github.com/Nurbek399) and [Turan Tastan](https://github.com/another-restless-student23). That version ranked professions with a CatBoost classifier trained on synthetic profiles and 2023 demand data. It is kept at the [`v1.1-diploma`](https://github.com/danialyermekov/careerflow/tree/v1.1-diploma) tag, and its notebooks are in [`ml/`](ml). The current version replaced the classifier with live vacancy data, because synthetic labels did not reflect real hiring.

## License and contact

[MIT](LICENSE). Vacancy texts belong to their sources; the site links to the originals.

Danial Yermekov · [contact@careerflow.live](mailto:contact@careerflow.live) · [GitHub](https://github.com/danialyermekov) · [LinkedIn](https://www.linkedin.com/in/danial-yermekov/). Ideas and bug reports: [careerflow.live/feedback](https://careerflow.live/feedback) or [issues](https://github.com/danialyermekov/careerflow/issues).
