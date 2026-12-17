# CareerFlow CLI

Terminal dashboard and CLI for Kazakhstan's IT job market, backed by [careerflow.live](https://careerflow.live).

## Run locally

From `cli/`:

```bash
uv sync --extra dev
uv run careerflow
```

Skip the full-screen pixel logo splash:

```bash
uv run careerflow --no-splash
```

Point at a local backend instead of production:

```bash
uv run careerflow --api-url http://127.0.0.1:8000
```

## Non-interactive commands

```bash
uv run careerflow market
uv run careerflow market "Data Analyst" --place country
uv run careerflow juniors
uv run careerflow juniors --experience 1-3 --json
uv run careerflow vacancies --level junior --limit 10
uv run careerflow match "python, sql, fastapi, docker"
```

## TUI hotkeys

- `1`–`4`: switch between Market, Juniors, Vacancies, and Match
- `j` / `k` or arrows: navigate rows
- `o`: open selected posting / top course / web page in browser
- `r`: clear cache and refresh live data from `careerflow.live`
- `q`: quit

## Packaging (uvx / Scoop)

- **PyPI / uvx:** once published as `careerflow-cli`, users run `uvx careerflow` or `pipx install careerflow-cli`.
- **Scoop (Windows):** build a single-file binary with PyInstaller (`pyinstaller --onefile --name careerflow src/careerflow_cli/main.py`) in GitHub Releases and point a Scoop bucket manifest (`careerflow.json`) at the release zip.
