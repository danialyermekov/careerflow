# CareerFlow CLI

Terminal dashboard and CLI for Kazakhstan's IT job market, backed by [careerflow.live](https://careerflow.live).

## Install

Once merged to `main`, install directly without cloning:

```bash
uv tool install "git+https://github.com/danialyermekov/careerflow#subdirectory=cli"
```

Or run locally from `cli/`:

```bash
uv sync --extra dev
uv run careerflow
```

Global flags:
- `--no-splash` — skip the full-screen pixel `CF` logo splash
- `--lang en|ru|kk` — interface and recommendation language
- `--api-url URL` — point at a local server (e.g. `http://127.0.0.1:8000`) instead of `careerflow.live`
- `--no-color` — disable ANSI colors (also honours standard `NO_COLOR=1`)

## Non-interactive commands

```bash
careerflow market
careerflow market "data analyst" --place kz
careerflow market da --level junior
careerflow professions
careerflow profession "аналитик данных"
careerflow juniors
careerflow juniors --experience 1-3 --json
careerflow vacancies --profession qa --place kz --salary-only --limit 15
careerflow vacancies --level junior --csv > junior_jobs.csv
careerflow vacancies --profession ml --watch 300
careerflow match "python, sql, fastapi, docker" --save
careerflow match --from-profile
careerflow learn
careerflow courses "power bi" --free
careerflow config --lang ru --place kz

# Account & personal commands (after `careerflow login`)
careerflow login
careerflow whoami
careerflow logout
careerflow applications
careerflow applications update <id-prefix> --status interview --note "HR call"
careerflow apply "https://hh.kz/vacancy/..."
careerflow history
careerflow roadmap --done sql
GEMINI_API_KEY=... careerflow ask "Which skill should I learn next?"
careerflow telegram
careerflow telegram link
```

Profession names are matched case-insensitively across English, Russian, Kazakh, slugs, and short aliases (`da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `fe`, `be`, `fs`, `devops`, `sec`, `sysadmin`, `1c`). `--place` accepts `kz`, `kazakhstan`, `country`, or `remote`.

## TUI hotkeys

- `1`–`5`: switch between Market, Juniors, Vacancies, Match, and Applications
- `j` / `k` or arrows: move row cursor in the active table
- `Enter`: select profession immediately or submit skills
- `/`: jump to the search / skills input
- `Esc`: leave input back to the table (or close help/splash)
- `o`: open selected posting, profession page, or top course in your browser
- `p`: open searchable profession filter picker (on Vacancies tab)
- `v`: jump straight to Vacancies for the selected profession (from Match, Market, or Juniors)
- `a`: add the selected vacancy to your Applications tracker (on Vacancies tab)
- `e`: toggle `Juniors only / Plus 1-3 yrs` (on Juniors tab)
- `t`: open `@careerflow_live_bot?start=juniors` in Telegram (on Juniors tab)
- `l`: switch language (`en` / `ru` / `kk`) and save to config
- `r`: clear cache and refresh live data from `careerflow.live`
- `?`: open keyboard help modal
- `q`: quit

## Configuration

Defaults live in `~/.config/careerflow/config.toml` (or `%APPDATA%\careerflow\config.toml` on Windows) and store `lang`, `default_place`, `api_url`, and saved `skills`. CLI tokens are stored in your OS keyring (with an owner-only `credentials.json` fallback when keyring is unavailable). AI keys for `careerflow ask` are read only from `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` in the environment and are never saved to disk.

## Packaging (uvx / Scoop)

- **PyPI / uvx:** once published as `careerflow-cli`, users run `uvx careerflow` or `pipx install careerflow-cli`.
- **Scoop (Windows):** build a single-file binary with PyInstaller (`pyinstaller --onefile --name careerflow src/careerflow_cli/main.py`) in GitHub Releases and point a Scoop bucket manifest (`careerflow.json`) at the release zip.
