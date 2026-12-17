"""CareerFlow multi-zone pixel TUI powered by Textual and careerflow.live."""
import asyncio
import contextlib
import time
import webbrowser
from typing import Any, ClassVar

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.events import Click, Key, Resize
from textual.screen import ModalScreen, Screen
from textual.timer import Timer
from textual.widgets import Button, ContentSwitcher, DataTable, Footer, Input, Static

from careerflow_cli import __version__
from careerflow_cli.api import ApiError, CareerFlowClient, source_name
from careerflow_cli.art import render_splash_logo
from careerflow_cli.auth_store import clear_token, save_token
from careerflow_cli.charts import (
    AMBER,
    GREEN,
    RED,
    TEXT,
    TEXT_MUTED,
    TEXT_SOFT,
    fmt_count,
    fmt_money,
    fmt_signed,
    pixel_bars,
    pixel_line_chart,
    skill_label,
)
from careerflow_cli.config import LANGS, UserConfig, load_config, save_config
from careerflow_cli.i18n import fmt_short_day, tr
from careerflow_cli.personal import STATUS_STYLES, default_device_name, extract_profile_skills
from careerflow_cli.professions import ALIASES, PROFESSIONS, local_profession, profession_slug

ALL_PROFESSIONS = '__all__'
TELEGRAM_JUNIORS_URL = 'https://t.me/careerflow_live_bot?start=juniors'
PRESETS: dict[str, str] = {
    'preset-data': 'python, sql, pandas, power bi, statistics',
    'preset-backend': 'python, sql, fastapi, postgresql, docker, git',
    'preset-frontend': 'javascript, typescript, react, html, css, git',
    'preset-qa': 'manual testing, sql, postman, selenium, jira, git',
}
VAC_SORTS = ('date', 'salary', 'match')


def _kpi_markup(label: str, value: str, sub: str = '', *, accent: str = TEXT, compact: bool = False) -> Text:
    out = Text()
    out.append(label.upper() + '\n', style=TEXT_MUTED)
    out.append(value, style=f'bold {accent}')
    if sub and not compact:
        out.append('\n' + sub, style=TEXT_SOFT)
    return out


def _salary_sort_key(item: dict[str, Any]) -> float:
    lo = item.get('salary_min') or 0
    hi = item.get('salary_max') or 0
    mid = (lo + hi) / 2 if (lo and hi) else (lo or hi)
    if not mid:
        return -1.0
    period = str(item.get('salary_period') or '').lower()
    if period in {'annual', 'year', 'yearly'}:
        mid /= 12.0
    currency = str(item.get('salary_currency') or '').upper()
    # Rough ordering weight so KZT and USD/EUR postings sort sensibly together.
    mult = {'USD': 500.0, 'EUR': 540.0, 'RUB': 5.0}.get(currency, 1.0)
    return mid * mult


class SplashScreen(Screen[None]):
    """Full-screen monochrome pixel CF logo splash shown on launch."""

    def __init__(self, status: str = 'connecting to careerflow.live...') -> None:
        super().__init__()
        self._status_text = status

    def compose(self) -> ComposeResult:
        with Vertical(id='splash-box'):
            yield Static(render_splash_logo(), id='splash-logo')
            yield Static('C A R E E R F L O W', id='splash-title')
            yield Static(f'KAZAKHSTAN IT JOB MARKET · TERMINAL v{__version__}', id='splash-sub')
            yield Static(self._status_text, id='splash-status')

    def on_mount(self) -> None:
        self.query_one('#splash-status', Static).update(self._status_text)

    def set_status(self, message: str) -> None:
        self._status_text = message
        if self.is_mounted:
            with contextlib.suppress(NoMatches):
                self.query_one('#splash-status', Static).update(message)

    def on_key(self, event: Key) -> None:
        event.stop()
        self.dismiss(None)

    def on_click(self, event: Click) -> None:
        event.stop()
        self.dismiss(None)


class HelpScreen(ModalScreen[None]):
    """Keyboard shortcut reference overlay opened with `?`."""

    def __init__(self, lang: str = 'en') -> None:
        super().__init__()
        self._lang = lang

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='help-box'):
            yield Static(str(strings['help_title']), id='help-title')
            yield Static(str(strings['help_body']), id='help-body')
            yield Static('Esc / ? to close', id='help-hint')

    def on_key(self, event: Key) -> None:
        if event.key in {'escape', 'question_mark', 'q'}:
            event.stop()
            self.dismiss(None)

    def on_click(self, event: Click) -> None:
        event.stop()
        self.dismiss(None)


class ProfessionPickerScreen(ModalScreen[str | None]):
    """Fast searchable profession picker modal for filtering Vacancies (`p`)."""

    def __init__(
        self,
        professions: list[dict[str, Any]],
        *,
        current: str | None = None,
        lang: str = 'en',
    ) -> None:
        super().__init__()
        self._lang = lang
        self._current = current
        by_name = {str(row['profession']): int(row.get('open', 0)) for row in professions if row.get('profession')}
        ordered = [str(row['profession']) for row in professions if row.get('profession')]
        for name in PROFESSIONS:
            if name not in by_name:
                ordered.append(name)
        self._entries: list[tuple[str, int]] = [(name, by_name.get(name, 0)) for name in ordered]
        self._row_keys: list[str] = []

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='picker-box'):
            yield Static(str(strings['picker_title']), id='picker-title')
            yield Input(placeholder=str(strings['picker_placeholder']), id='picker-input')
            yield DataTable(id='picker-table', cursor_type='row')
            yield Static('Enter: select · ↑/↓: move · Esc: cancel', id='picker-hint')

    def on_mount(self) -> None:
        table = self.query_one('#picker-table', DataTable)
        table.add_columns('Profession', 'Open')
        self._populate('')
        self.query_one('#picker-input', Input).focus()

    def _populate(self, query: str) -> None:
        table = self.query_one('#picker-table', DataTable)
        table.clear()
        self._row_keys = []
        needle = query.strip().lower()
        alias_target = ALIASES.get(needle)
        all_label = str(tr(self._lang)['all_professions'])
        total_open = sum(cnt for _, cnt in self._entries)
        if not needle or all_label.lower().startswith(needle) or 'all'.startswith(needle):
            table.add_row(all_label, fmt_count(total_open) if total_open else '—', key=ALL_PROFESSIONS)
            self._row_keys.append(ALL_PROFESSIONS)
        ranked: list[tuple[int, str, str, int]] = []
        for canonical, count in self._entries:
            display = local_profession(canonical, self._lang)
            slug = profession_slug(canonical)
            if needle:
                if alias_target == canonical:
                    prio = 0
                elif canonical.lower().startswith(needle) or display.lower().startswith(needle) or slug.startswith(needle):
                    prio = 1
                elif needle in canonical.lower() or needle in display.lower() or needle in slug:
                    prio = 2
                else:
                    continue
            else:
                prio = 3
            ranked.append((prio, canonical, display, count))
        ranked.sort(key=lambda item: (item[0], -item[3], item[1]))
        for _, canonical, display, count in ranked:
            marker = '● ' if canonical == self._current else ''
            table.add_row(f'{marker}{display}', fmt_count(count) if count else '—', key=canonical)
            self._row_keys.append(canonical)
        if self._row_keys:
            table.move_cursor(row=0)

    def _select_highlighted(self) -> None:
        table = self.query_one('#picker-table', DataTable)
        if not self._row_keys:
            return
        idx = max(0, min(table.cursor_row, len(self._row_keys) - 1))
        self.dismiss(self._row_keys[idx])

    @on(Input.Changed, '#picker-input')
    def _on_filter(self, event: Input.Changed) -> None:
        self._populate(event.value)

    @on(Input.Submitted, '#picker-input')
    def _on_submit(self) -> None:
        self._select_highlighted()

    @on(DataTable.RowSelected, '#picker-table')
    def _on_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.row_key.value is not None:
            self.dismiss(str(event.row_key.value))

    def on_key(self, event: Key) -> None:
        if event.key == 'escape':
            event.stop()
            self.dismiss(None)
            return
        table = self.query_one('#picker-table', DataTable)
        if event.key == 'down':
            event.stop()
            table.action_cursor_down()
        elif event.key == 'up':
            event.stop()
            table.action_cursor_up()
        elif not isinstance(self.focused, Input):
            if event.key == 'j':
                event.stop()
                table.action_cursor_down()
            elif event.key == 'k':
                event.stop()
                table.action_cursor_up()


class LoginScreen(ModalScreen[bool]):
    """In-TUI device-code login modal backed by POST /cli/auth/start and /cli/auth/poll."""

    def __init__(self, client: CareerFlowClient, *, lang: str = 'en', open_browser: bool = True) -> None:
        super().__init__()
        self._client = client
        self._lang = lang
        self._open_browser = open_browser
        self._verify_url: str = ''

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='login-box'):
            yield Static(str(strings['login_title']), id='login-title')
            yield Static(str(strings['login_connecting']), id='login-prompt')
            yield Static('---- ----', id='login-code')
            yield Static('', id='login-status')
            with Horizontal(id='login-actions'):
                yield Button(str(strings['login_open_browser']), id='login-open-btn', classes='action-btn action-btn-primary -hidden')
                yield Button(str(strings['login_cancel']), id='login-cancel-btn', classes='action-btn')

    def on_mount(self) -> None:
        self._start_and_poll()

    @work(exclusive=True, group='tui-login')
    async def _start_and_poll(self) -> None:
        strings = tr(self._lang)
        try:
            started = await self._client.cli_auth_start(default_device_name())
        except ApiError as error:
            msg = str(strings['login_unavailable']) if error.status_code in {404, 405} else str(error)
            self.query_one('#login-prompt', Static).update(f'[{RED}]{msg}[/]')
            self.query_one('#login-code', Static).update('—')
            return

        user_code = str(started['user_code'])
        device_code = str(started['device_code'])
        url = str(started.get('verification_uri_complete') or f'{self._client.base_url}/cli?code={user_code}')
        interval = max(1, int(started.get('interval') or 5))
        expires_in = max(30, int(started.get('expires_in') or 600))
        self._verify_url = url

        self.query_one('#login-prompt', Static).update(str(strings['login_prompt']))
        self.query_one('#login-code', Static).update(user_code)
        self.query_one('#login-open-btn', Button).remove_class('-hidden')
        status_text = Text()
        status_text.append(url, style=f'underline {GREEN} link {url}')
        status_text.append('\n' + str(strings['login_waiting']), style=TEXT_MUTED)
        self.query_one('#login-status', Static).update(status_text)
        if self._open_browser:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(url)

        deadline = time.monotonic() + expires_in
        while time.monotonic() < deadline:
            await asyncio.sleep(interval)
            try:
                polled = await self._client.cli_auth_poll(device_code)
            except ApiError as error:
                self.query_one('#login-status', Static).update(f'[{RED}]{error}[/]')
                return
            status = polled.get('status')
            if status == 'pending':
                continue
            if status == 'approved' and polled.get('token'):
                token = str(polled['token'])
                save_token(token, self._client.base_url)
                self._client.set_token(token)
                self.dismiss(True)
                return
            if status == 'denied':
                self.query_one('#login-status', Static).update(f'[{RED}]Sign-in declined in browser.[/]')
                return
            self.query_one('#login-status', Static).update(f'[{RED}]Sign-in code expired.[/]')
            return

    @on(Button.Pressed, '#login-open-btn')
    def _on_open_browser(self) -> None:
        if self._verify_url:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(self._verify_url)

    @on(Button.Pressed, '#login-cancel-btn')
    def _on_cancel(self) -> None:
        self.dismiss(False)

    def on_key(self, event: Key) -> None:
        if event.key == 'escape':
            event.stop()
            self.dismiss(False)


class CareerFlowApp(App[None]):
    """Multi-zone CareerFlow terminal dashboard."""

    CSS_PATH = 'styles.tcss'
    TITLE = 'CareerFlow Terminal'
    BINDINGS: ClassVar[list[Binding]] = [
        Binding('1', 'switch_tab("pane-market")', 'Market', show=False),
        Binding('2', 'switch_tab("pane-juniors")', 'Juniors', show=False),
        Binding('3', 'switch_tab("pane-vacancies")', 'Vacancies', show=False),
        Binding('4', 'switch_tab("pane-match")', 'Match', show=False),
        Binding('5', 'switch_tab("pane-applications")', 'Apps', show=False),
        Binding('j', 'cursor_down', 'Down', show=False),
        Binding('k', 'cursor_up', 'Up', show=False),
        Binding('slash', 'focus_search', 'Search'),
        Binding('o', 'open_selected', 'Open URL'),
        Binding('p', 'pick_profession', 'Role'),
        Binding('v', 'view_vacancies', 'Vacancies'),
        Binding('a', 'track_vacancy', 'Track'),
        Binding('e', 'toggle_experience', '1-3 yrs'),
        Binding('t', 'open_telegram', 'Telegram'),
        Binding('u', 'open_account', 'Login'),
        Binding('l', 'cycle_lang', 'Lang'),
        Binding('question_mark', 'show_help', 'Help'),
        Binding('r', 'refresh_data', 'Refresh'),
        Binding('q', 'quit', 'Quit'),
    ]

    def __init__(
        self,
        *,
        client: CareerFlowClient | None = None,
        api_url: str | None = None,
        token: str | None = None,
        show_splash: bool = True,
        initial_tab: str = 'pane-market',
        lang: str | None = None,
        config: UserConfig | None = None,
    ) -> None:
        super().__init__()
        self._config = config or load_config()
        self._lang = lang if lang in LANGS else self._config.lang
        resolved_url = api_url or self._config.api_url or None
        self._owns_client = client is None
        self.client = client or CareerFlowClient(base_url=resolved_url, token=token)
        self._show_splash = show_splash
        self._initial_tab = initial_tab
        self._splash: SplashScreen | None = None

        # Layout state
        self._narrow: bool = False
        self._short: bool = False
        self._latest_history: dict[str, Any] | None = None
        self._latest_salary: dict[str, Any] | None = None
        self._latest_juniors: dict[str, Any] | None = None
        self._ticker_counts: tuple[int, int, str] = (0, 0, '')

        # Market tab state
        self._all_professions: list[dict[str, Any]] = []
        self._market_professions: list[dict[str, Any]] = []
        self._populating_profs: bool = False
        self._selected_profession: str | None = None
        self._market_place: str = self._config.default_place
        self._market_level: str = ''
        self._prof_filter: str = ''
        self._market_debounce: Timer | None = None

        # Juniors tab state
        self._juniors_experience: str = ''
        self._juniors_selected_prof: str | None = None

        # Vacancies tab state (decoupled from Market selection!)
        self._vac_profession: str | None = None
        self._vac_place: str = self._config.default_place
        self._vac_level: str = ''
        self._vac_salary_only: bool = False
        self._vac_sort: str = 'date'
        self._vac_query: str = ''
        self._vac_items: list[dict[str, Any]] = []
        self._vac_total: int = 0
        self._vac_selected: dict[str, Any] | None = None

        # Match tab state
        self._saved_skills: list[str] = list(self._config.skills)
        self._match_result: dict[str, Any] | None = None
        self._match_professions: list[tuple[str, float]] = []
        self._match_selected_prof: str | None = None
        self._match_primary_url: str | None = None
        self._profile_skills_checked: bool = False

        # Applications tab state
        self._apps_items: list[dict[str, Any]] = []
        self._apps_summary: dict[str, Any] = {}
        self._apps_status_filter: str = ''
        self._apps_selected: dict[str, Any] | None = None
        self._apps_loaded: bool = False

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in {'toggle_experience', 'open_telegram'}:
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-juniors'
        if action == 'track_vacancy':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-vacancies'
        if action == 'pick_profession':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-vacancies'
        if action == 'view_vacancies':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane in {'pane-match', 'pane-market', 'pane-juniors'}
        return True

    def compose(self) -> ComposeResult:
        with Horizontal(id='hud'):
            yield Static('[bold #FAFAFA]▀▄ CF[/]  CAREERFLOW', id='hud-brand')
            with Horizontal(id='hud-tabs'):
                yield Button('[1] MARKET', id='tab-market', classes='tab-btn -selected')
                yield Button('[2] JUNIORS', id='tab-juniors', classes='tab-btn')
                yield Button('[3] VACANCIES', id='tab-vacancies', classes='tab-btn')
                yield Button('[4] MATCH', id='tab-match', classes='tab-btn')
                yield Button('[5] APPS', id='tab-applications', classes='tab-btn')
            yield Static('loading...', id='hud-ticker')

        with ContentSwitcher(initial=self._initial_tab, id='switcher'):
            # ─── TAB 1: MARKET ────────────────────────────────────────
            with Container(id='pane-market', classes='tab-pane'):
                with Horizontal(classes='split-h'):
                    with Vertical(id='market-prof-zone', classes='zone col-left-narrow') as prof_zone:
                        prof_zone.border_title = 'PROFESSIONS'
                        yield Input(placeholder='Filter professions... (Esc to leave)', id='market-prof-search')
                        yield DataTable(id='market-prof-table', cursor_type='row')
                    with Vertical(classes='col-right-wide'):
                        with Horizontal(classes='toolbar'):
                            yield Button('All places', id='mf-place-all', classes='pill -selected')
                            yield Button('KZ', id='mf-place-kz', classes='pill')
                            yield Button('Remote', id='mf-place-remote', classes='pill')
                            yield Button('Junior', id='mf-level-junior', classes='pill')
                        with Horizontal(classes='kpi-row'):
                            yield Static(_kpi_markup('Open now', '—'), id='kpi-open', classes='kpi-tile')
                            yield Static(_kpi_markup('In KZ', '—'), id='kpi-kz', classes='kpi-tile')
                            yield Static(_kpi_markup('Remote', '—'), id='kpi-remote', classes='kpi-tile')
                            yield Static(_kpi_markup('Median / mo', '—'), id='kpi-salary', classes='kpi-tile kpi-tile-last')
                        with Container(id='market-trend-zone', classes='zone') as trend_zone:
                            trend_zone.border_title = 'DAILY OPEN VACANCIES (30D)'
                            yield Static('Loading chart...', id='market-trend-chart')
                        with Horizontal(id='market-bottom'):
                            with VerticalScroll(id='market-skills-zone', classes='zone col-half-l') as skills_zone:
                                skills_zone.border_title = 'TOP SKILLS'
                                yield Static('Loading skills...', id='market-skills-bars')
                            with VerticalScroll(id='market-sources-zone', classes='zone col-half-r') as src_zone:
                                src_zone.border_title = 'SOURCES & SALARIES'
                                yield Static('Loading breakdown...', id='market-sources-body')

            # ─── TAB 2: JUNIORS ───────────────────────────────────────
            with Container(id='pane-juniors', classes='tab-pane'):
                with Horizontal(classes='toolbar'):
                    yield Button('Juniors only', id='jf-junior', classes='pill -selected')
                    yield Button('Plus 1-3 yrs', id='jf-1-3', classes='pill')
                    yield Button('Telegram (t)', id='jf-telegram', classes='pill pill-muted')
                with Horizontal(classes='kpi-row'):
                    yield Static(_kpi_markup('Open to juniors', '—'), id='jkpi-open', classes='kpi-tile')
                    yield Static(_kpi_markup('In KZ', '—'), id='jkpi-kz', classes='kpi-tile')
                    yield Static(_kpi_markup('Remote', '—'), id='jkpi-remote', classes='kpi-tile')
                    yield Static(_kpi_markup('1-3 yrs on hh.kz', '—'), id='jkpi-1-3', classes='kpi-tile kpi-tile-last')
                with Horizontal(classes='split-h'):
                    with Vertical(id='juniors-prof-zone', classes='zone col-half-l') as jprof_zone:
                        jprof_zone.border_title = 'WHERE ENTRY IS EASIER'
                        yield DataTable(id='juniors-prof-table', cursor_type='row')
                    with Vertical(classes='col-half-r'):
                        with VerticalScroll(id='juniors-skills-zone', classes='zone') as jskills_zone:
                            jskills_zone.border_title = 'JUNIOR SKILLS'
                            yield Static('Loading junior skills...', id='juniors-skills-bars')
                        with VerticalScroll(id='juniors-meta-zone', classes='zone') as jmeta_zone:
                            jmeta_zone.border_title = 'SALARIES & EMPLOYERS'
                            yield Static('Loading salaries...', id='juniors-meta-body')

            # ─── TAB 3: VACANCIES ─────────────────────────────────────
            with Container(id='pane-vacancies', classes='tab-pane'):
                with Horizontal(classes='toolbar-input'):
                    yield Input(placeholder='Filter loaded postings... (Esc to leave)', id='vac-search')
                    yield Button('Role: All (p)', id='vf-prof-clear', classes='pill pill-muted')
                    yield Button('✕', id='vf-prof-reset', classes='pill -hidden')
                    yield Button('Load more', id='vac-more-btn', classes='pill')
                with Horizontal(classes='toolbar'):
                    yield Button('All', id='vf-place-all', classes='pill -selected')
                    yield Button('KZ', id='vf-place-kz', classes='pill')
                    yield Button('Remote', id='vf-place-remote', classes='pill')
                    yield Button('Junior', id='vf-level-junior', classes='pill')
                    yield Button('With salary', id='vf-salary-only', classes='pill')
                    yield Button('Sort: Date', id='vf-sort-btn', classes='pill pill-muted')
                with Horizontal(classes='split-h'):
                    with Vertical(id='vac-list-zone', classes='zone col-vac-list') as vlist_zone:
                        vlist_zone.border_title = 'OPEN VACANCIES'
                        yield DataTable(id='vac-table', cursor_type='row')
                    with VerticalScroll(id='vac-detail-zone', classes='zone col-vac-detail') as vdet_zone:
                        vdet_zone.border_title = 'POSTING INSPECTOR'
                        yield Static('Select a vacancy to inspect.', id='vac-detail-body')
                        yield Button('Add to applications (a)', id='vac-track-btn', classes='action-btn action-btn-primary')
                        yield Button('Open original posting (o)', id='vac-open-btn', classes='action-btn')

            # ─── TAB 4: MATCH ─────────────────────────────────────────
            with Container(id='pane-match', classes='tab-pane'):
                with Horizontal(classes='toolbar-input'):
                    yield Input(
                        value=', '.join(self._saved_skills),
                        placeholder='Your skills, comma-separated... (Esc to leave)',
                        id='match-input',
                    )
                    yield Button('Match', id='match-run-btn', classes='action-btn action-btn-primary')
                    yield Button('Data', id='preset-data', classes='pill')
                    yield Button('Backend', id='preset-backend', classes='pill')
                    yield Button('Frontend', id='preset-frontend', classes='pill')
                    yield Button('QA', id='preset-qa', classes='pill')
                with Horizontal(classes='split-h'):
                    with Vertical(id='match-rank-zone', classes='zone col-half-l') as mrank_zone:
                        mrank_zone.border_title = 'RANKED PROFESSIONS'
                        yield DataTable(id='match-table', cursor_type='row')
                    with VerticalScroll(id='match-gap-zone', classes='zone col-half-r') as mgap_zone:
                        mgap_zone.border_title = 'SKILL GAP & FREE COURSES'
                        yield Static(str(tr(self._lang)['match_hint']), id='match-gap-body')
                        yield Button('View vacancies (v)', id='match-vac-btn', classes='action-btn action-btn-primary -hidden')

            # ─── TAB 5: APPLICATIONS ──────────────────────────────────
            with Container(id='pane-applications', classes='tab-pane'):
                with Horizontal(classes='toolbar'):
                    yield Button('All', id='af-all', classes='pill -selected')
                    yield Button('Applied', id='af-applied', classes='pill')
                    yield Button('Interview', id='af-interview', classes='pill')
                    yield Button('Offer', id='af-offer', classes='pill')
                    yield Button('Rejected', id='af-rejected', classes='pill')
                    yield Button('No reply', id='af-no_response', classes='pill')
                    yield Button('Sign out', id='apps-logout-btn', classes='pill pill-muted -hidden')
                with Horizontal(classes='kpi-row'):
                    yield Static(_kpi_markup('Tracked', '—'), id='akpi-total', classes='kpi-tile')
                    yield Static(_kpi_markup('Interviews', '—'), id='akpi-interviews', classes='kpi-tile')
                    yield Static(_kpi_markup('Offers', '—'), id='akpi-offers', classes='kpi-tile')
                    yield Static(_kpi_markup('Answer rate', '—'), id='akpi-rate', classes='kpi-tile kpi-tile-last')
                with Horizontal(classes='split-h'):
                    with Vertical(id='apps-list-zone', classes='zone col-vac-list') as alist_zone:
                        alist_zone.border_title = 'APPLICATIONS'
                        yield DataTable(id='apps-table', cursor_type='row')
                    with VerticalScroll(id='apps-detail-zone', classes='zone col-vac-detail') as adet_zone:
                        adet_zone.border_title = 'APPLICATION INSPECTOR'
                        yield Static(str(tr(self._lang)['apps_signed_out']), id='apps-detail-body')
                        yield Button('Sign in to CareerFlow (u)', id='apps-login-btn', classes='action-btn action-btn-primary')
                        with Vertical(id='apps-status-bar', classes='-hidden'):
                            with Horizontal(classes='apps-status-row'):
                                yield Button('Applied', id='ast-applied', classes='pill')
                                yield Button('Interview', id='ast-interview', classes='pill')
                                yield Button('Offer', id='ast-offer', classes='pill')
                            with Horizontal(classes='apps-status-row'):
                                yield Button('Rejected', id='ast-rejected', classes='pill')
                                yield Button('No reply', id='ast-no_response', classes='pill')
                        yield Button('Open original posting (o)', id='apps-open-btn', classes='action-btn -hidden')

        yield Footer()

    def on_mount(self) -> None:
        self._init_tables()
        self._apply_responsive(self.size.width, self.size.height)
        self._apply_language_labels()
        self._sync_default_place_pills()
        if self._show_splash:
            self._splash = SplashScreen()
            self.push_screen(self._splash)
        self._load_initial()

    async def on_unmount(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def on_resize(self, event: Resize) -> None:
        self._apply_responsive(event.size.width, event.size.height)

    def _base(self) -> Screen[Any]:
        return self.screen_stack[0]

    def _apply_responsive(self, width: int, height: int) -> None:
        was_narrow, was_short = self._narrow, self._short
        self._narrow = width < 120
        self._short = height < 36
        base = self._base()
        base.set_class(self._narrow, '-narrow')
        base.set_class(self._short, '-short')
        if self.is_mounted:
            self._update_hud_chrome()
            if was_narrow != self._narrow or was_short != self._short:
                if self._all_professions:
                    self._populate_professions_table()
                if self._latest_history is not None:
                    self._render_market_data(self._latest_history, self._latest_salary)
                if self._latest_juniors is not None:
                    self._render_juniors_data(self._latest_juniors)
                if self._vac_items:
                    self._render_vacancies_table()

    def _update_hud_chrome(self) -> None:
        base = self._base()
        strings = tr(self._lang)
        tabs_dict = strings['tabs_short'] if self._narrow else strings['tabs']
        assert isinstance(tabs_dict, dict)
        compact_brand = self._narrow or self.size.width < 136
        brand = '[bold #FAFAFA]▀▄ CF[/]' if compact_brand else '[bold #FAFAFA]▀▄ CF[/]  CAREERFLOW'
        base.query_one('#hud-brand', Static).update(brand)
        base.query_one('#tab-market', Button).label = f"[1]{tabs_dict['market']}" if self._narrow else f"[1] {tabs_dict['market']}"
        base.query_one('#tab-juniors', Button).label = f"[2]{tabs_dict['juniors']}" if self._narrow else f"[2] {tabs_dict['juniors']}"
        base.query_one('#tab-vacancies', Button).label = f"[3]{tabs_dict['vacancies']}" if self._narrow else f"[3] {tabs_dict['vacancies']}"
        base.query_one('#tab-match', Button).label = f"[4]{tabs_dict['match']}" if self._narrow else f"[4] {tabs_dict['match']}"
        base.query_one('#tab-applications', Button).label = f"[5]{tabs_dict['applications']}" if self._narrow else f"[5] {tabs_dict['applications']}"
        self._render_ticker()

    def _render_ticker(self) -> None:
        open_n, jun_n, updated = self._ticker_counts
        if not open_n and not updated:
            return
        day = fmt_short_day(updated, self._lang)
        upd_tpl = str(tr(self._lang)['updated'])
        upd = upd_tpl.format(day=day) if day else ''
        ticker = self._base().query_one('#hud-ticker', Static)
        if self._narrow or self.size.width < 142:
            ticker.update(
                f'[bold #16A34A]{fmt_count(open_n)}[/]·[bold #FAFAFA]{fmt_count(jun_n)}[/] · {upd}'
            )
        else:
            ticker.update(
                f'[bold #16A34A]{fmt_count(open_n)}[/] OPEN · [bold #FAFAFA]{fmt_count(jun_n)}[/] JUNIOR · {upd}'
            )

    def _apply_language_labels(self) -> None:
        strings = tr(self._lang)
        zones = strings['zones']
        assert isinstance(zones, dict)
        self._update_hud_chrome()
        self.query_one('#market-prof-zone', Vertical).border_title = str(zones['professions'])
        self.query_one('#market-skills-zone', VerticalScroll).border_title = str(zones['skills'])
        self.query_one('#market-sources-zone', VerticalScroll).border_title = str(zones['sources'])
        self.query_one('#juniors-prof-zone', Vertical).border_title = str(zones['juniors_prof'])
        self.query_one('#juniors-skills-zone', VerticalScroll).border_title = str(zones['juniors_skills'])
        self.query_one('#juniors-meta-zone', VerticalScroll).border_title = str(zones['juniors_meta'])
        self.query_one('#vac-detail-zone', VerticalScroll).border_title = str(zones['vac_detail'])
        self.query_one('#match-rank-zone', Vertical).border_title = str(zones['match_rank'])
        self.query_one('#match-gap-zone', VerticalScroll).border_title = str(zones['match_gap'])
        self.query_one('#apps-list-zone', Vertical).border_title = str(zones['apps_list'])
        self.query_one('#apps-detail-zone', VerticalScroll).border_title = str(zones['apps_detail'])

        self.query_one('#market-prof-search', Input).placeholder = str(strings['prof_placeholder'])
        self.query_one('#vac-search', Input).placeholder = str(strings['vac_placeholder'])
        self.query_one('#match-input', Input).placeholder = str(strings['match_placeholder'])
        self.query_one('#match-run-btn', Button).label = str(strings['match_btn'])
        self.query_one('#mf-place-all', Button).label = str(strings['all_places'])
        self.query_one('#mf-place-kz', Button).label = str(strings['kz'])
        self.query_one('#mf-place-remote', Button).label = str(strings['remote'])
        self.query_one('#mf-level-junior', Button).label = str(strings['junior'])
        self.query_one('#jf-junior', Button).label = str(strings['juniors_only'])
        self.query_one('#jf-1-3', Button).label = str(strings['plus_1_3'])
        self.query_one('#jf-telegram', Button).label = str(strings['telegram_btn'])
        self.query_one('#vf-place-all', Button).label = str(strings['all_places'])
        self.query_one('#vf-place-kz', Button).label = str(strings['kz'])
        self.query_one('#vf-place-remote', Button).label = str(strings['remote'])
        self.query_one('#vf-level-junior', Button).label = str(strings['junior'])
        self.query_one('#vf-salary-only', Button).label = str(strings['salary_only'])
        self.query_one('#vac-more-btn', Button).label = str(strings['load_more'])
        self.query_one('#vac-track-btn', Button).label = str(strings['track_btn'])
        self.query_one('#vac-open-btn', Button).label = str(strings['open_btn'])
        self.query_one('#apps-open-btn', Button).label = str(strings['open_btn'])
        self.query_one('#apps-login-btn', Button).label = str(strings['login_btn'])
        self.query_one('#apps-logout-btn', Button).label = str(strings['logout_btn'])
        self._update_match_vac_btn()
        self._sync_apps_auth_ui()
        if not self._apps_loaded:
            compact_kpi = self._short or self._narrow
            self.query_one('#akpi-total', Static).update(_kpi_markup(str(strings['apps_total']), '—', compact=compact_kpi))
            self.query_one('#akpi-interviews', Static).update(_kpi_markup(str(strings['apps_interviews']), '—', compact=compact_kpi))
            self.query_one('#akpi-offers', Static).update(_kpi_markup(str(strings['apps_offers']), '—', compact=compact_kpi))
            self.query_one('#akpi-rate', Static).update(_kpi_markup(str(strings['apps_answer_rate']), '—', compact=compact_kpi))
        for suffix, key in (
            ('all', 'apps_all'),
            ('applied', 'apps_applied'),
            ('interview', 'apps_interview'),
            ('offer', 'apps_offer'),
            ('rejected', 'apps_rejected'),
            ('no_response', 'apps_no_response'),
        ):
            self.query_one(f'#af-{suffix}', Button).label = str(strings[key])
            if suffix != 'all':
                self.query_one(f'#ast-{suffix}', Button).label = str(strings[key])
        self._update_vac_prof_pill()
        self._update_vac_sort_pill()

    def _sync_default_place_pills(self) -> None:
        if not self._market_place:
            return
        mp = {'country': 'mf-place-kz', 'remote': 'mf-place-remote'}.get(self._market_place, 'mf-place-all')
        for pid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
            self.query_one(f'#{pid}', Button).set_class(pid == mp, '-selected')
        vp = {'country': 'vf-place-kz', 'remote': 'vf-place-remote'}.get(self._vac_place, 'vf-place-all')
        for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
            self.query_one(f'#{pid}', Button).set_class(pid == vp, '-selected')

    def _init_tables(self) -> None:
        prof_table = self.query_one('#market-prof-table', DataTable)
        prof_table.add_columns('Profession', 'Open', 'Δ')

        j_table = self.query_one('#juniors-prof-table', DataTable)
        j_table.add_columns('Profession', 'Jun', 'Open', 'Share')

        v_table = self.query_one('#vac-table', DataTable)
        v_table.add_columns('Title', 'Company', 'Place', 'Source')

        m_table = self.query_one('#match-table', DataTable)
        m_table.add_columns('#', 'Profession', 'Fit', 'Bar')

        a_table = self.query_one('#apps-table', DataTable)
        a_table.add_columns('Title', 'Company', 'Status', 'Updated')

    def _active_table(self) -> DataTable[Any]:
        pane = self.query_one('#switcher', ContentSwitcher).current
        table_id = {
            'pane-market': '#market-prof-table',
            'pane-juniors': '#juniors-prof-table',
            'pane-vacancies': '#vac-table',
            'pane-match': '#match-table',
            'pane-applications': '#apps-table',
        }.get(pane, '#market-prof-table')
        return self.query_one(table_id, DataTable)

    # ─── Key handling (Esc leaves Input cleanly!) ─────────────────────
    def on_key(self, event: Key) -> None:
        if event.key == 'escape' and isinstance(self.focused, Input):
            event.stop()
            self._active_table().focus()

    # ─── Navigation & global bindings ─────────────────────────────────
    def action_switch_tab(self, pane_id: str, *, skip_vac_autoload: bool = False) -> None:
        switcher = self.query_one('#switcher', ContentSwitcher)
        switcher.current = pane_id
        mapping = {
            'pane-market': 'tab-market',
            'pane-juniors': 'tab-juniors',
            'pane-vacancies': 'tab-vacancies',
            'pane-match': 'tab-match',
            'pane-applications': 'tab-applications',
        }
        for pid, btn_id in mapping.items():
            self.query_one(f'#{btn_id}', Button).set_class(pid == pane_id, '-selected')
        self.refresh_bindings()
        if pane_id == 'pane-vacancies' and not self._vac_items and not skip_vac_autoload:
            self._load_vacancies(reset=True)
        if pane_id == 'pane-match':
            if self._saved_skills and self._match_result is None:
                self._run_match(', '.join(self._saved_skills))
            elif not self._saved_skills and self.client.is_authenticated and not self._profile_skills_checked:
                self._load_profile_skills_for_match()
        if pane_id == 'pane-applications':
            self._load_applications(fresh=not self._apps_loaded)
        self._active_table().focus()

    def action_cursor_down(self) -> None:
        if isinstance(self.focused, Input):
            return
        self._active_table().action_cursor_down()

    def action_cursor_up(self) -> None:
        if isinstance(self.focused, Input):
            return
        self._active_table().action_cursor_up()

    def action_focus_search(self) -> None:
        pane = self.query_one('#switcher', ContentSwitcher).current
        target = {
            'pane-market': '#market-prof-search',
            'pane-vacancies': '#vac-search',
            'pane-match': '#match-input',
        }.get(pane)
        if target:
            self.query_one(target, Input).focus()

    def action_show_help(self) -> None:
        if isinstance(self.focused, Input):
            return
        self.push_screen(HelpScreen(self._lang))

    def action_cycle_lang(self) -> None:
        if isinstance(self.focused, Input):
            return
        idx = (LANGS.index(self._lang) + 1) % len(LANGS)
        self._lang = LANGS[idx]
        self._config.lang = self._lang
        try:
            save_config(self._config)
        except OSError:
            pass
        self._apply_language_labels()
        if self._all_professions:
            self._populate_professions_table()
        if self._latest_history is not None:
            self._render_market_data(self._latest_history, self._latest_salary)
        if self._latest_juniors is not None:
            self._render_juniors_data(self._latest_juniors)
        if self._vac_items:
            self._render_vacancies_table()
        self.notify(f'Language: {self._lang.upper()}')

    def action_refresh_data(self) -> None:
        self.client.clear_cache()
        self.notify('Refreshing live data from careerflow.live...')
        self._load_initial(fresh=True)
        pane = self.query_one('#switcher', ContentSwitcher).current
        if pane == 'pane-vacancies':
            self._load_vacancies(reset=True, fresh=True)
        elif pane == 'pane-applications':
            self._load_applications(fresh=True)

    def action_track_vacancy(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        if not self._vac_selected:
            self.notify('Select a vacancy first.', severity='warning')
            return
        self._track_selected_vacancy(self._vac_selected)

    def action_pick_profession(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        self._open_profession_picker()

    def _open_profession_picker(self) -> None:
        def _apply_choice(choice: str | None) -> None:
            if choice is None:
                return
            self._vac_profession = None if choice == ALL_PROFESSIONS else choice
            self._update_vac_prof_pill()
            self._load_vacancies(reset=True)

        self.push_screen(
            ProfessionPickerScreen(self._all_professions, current=self._vac_profession, lang=self._lang),
            callback=_apply_choice,
        )

    def _open_vacancies_for(self, profession: str | None, *, level: str | None = None) -> None:
        self._vac_profession = profession
        if level is not None:
            self._vac_level = level
            self.query_one('#vf-level-junior', Button).set_class(self._vac_level == 'junior', '-selected')
        self._update_vac_prof_pill()
        self.action_switch_tab('pane-vacancies', skip_vac_autoload=True)
        self._load_vacancies(reset=True)

    def action_view_vacancies(self) -> None:
        if isinstance(self.focused, Input):
            return
        pane = self.query_one('#switcher', ContentSwitcher).current
        if pane == 'pane-match':
            if not self._match_selected_prof:
                self.notify('Run a skill match first.', severity='warning')
                return
            self._open_vacancies_for(self._match_selected_prof)
        elif pane == 'pane-market':
            self._open_vacancies_for(self._selected_profession)
        elif pane == 'pane-juniors':
            self._open_vacancies_for(self._juniors_selected_prof, level='junior')

    def action_toggle_experience(self) -> None:
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-juniors':
            return
        next_exp = '' if self._juniors_experience == '1-3' else '1-3'
        self._juniors_experience = next_exp
        self.query_one('#jf-junior', Button).set_class(next_exp == '', '-selected')
        self.query_one('#jf-1-3', Button).set_class(next_exp == '1-3', '-selected')
        self._load_juniors()

    def action_open_telegram(self) -> None:
        webbrowser.open(TELEGRAM_JUNIORS_URL)
        self.notify(f'Opened {TELEGRAM_JUNIORS_URL}')

    def action_open_account(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.client.is_authenticated:
            self.action_switch_tab('pane-applications')
        else:
            self._open_login_modal()

    def _open_login_modal(self) -> None:
        def _after_login(signed_in: bool | None) -> None:
            if not signed_in:
                return
            self._apps_loaded = False
            self._profile_skills_checked = False
            self._sync_apps_auth_ui()
            self.notify('Signed in to CareerFlow.')
            self._load_applications(fresh=True)
            if not self._saved_skills:
                self._load_profile_skills_for_match()

        self.push_screen(LoginScreen(self.client, lang=self._lang), callback=_after_login)

    @work(exclusive=True, group='tui-logout')
    async def _logout_from_tui(self) -> None:
        if self.client.is_authenticated:
            with contextlib.suppress(ApiError):
                await self.client.cli_auth_logout()
        clear_token(self.client.base_url)
        self.client.set_token(None)
        self._apps_loaded = False
        self._apps_items = []
        self._apps_summary = {}
        self._apps_selected = None
        self._sync_apps_auth_ui()
        self._load_applications(fresh=True)
        self.notify('Signed out.')

    def _sync_apps_auth_ui(self) -> None:
        base = self._base()
        authed = self.client.is_authenticated
        has_sel = authed and self._apps_selected is not None
        with contextlib.suppress(NoMatches):
            base.query_one('#apps-login-btn', Button).set_class(authed, '-hidden')
            base.query_one('#apps-logout-btn', Button).set_class(not authed, '-hidden')
            base.query_one('#apps-status-bar', Vertical).set_class(not has_sel, '-hidden')
            base.query_one('#apps-open-btn', Button).set_class(not has_sel, '-hidden')

    def action_open_selected(self) -> None:
        pane = self.query_one('#switcher', ContentSwitcher).current
        url: str | None = None
        if pane == 'pane-vacancies' and self._vac_selected:
            url = self._vac_selected.get('url')
        elif pane == 'pane-applications' and self._apps_selected:
            url = self._apps_selected.get('url')
        elif pane == 'pane-match' and self._match_primary_url:
            url = self._match_primary_url
        elif pane == 'pane-juniors':
            suffix = '?experience=1-3' if self._juniors_experience == '1-3' else ''
            url = f'{self.client.base_url}/juniors{suffix}'
        elif pane == 'pane-market':
            if self._selected_profession:
                url = f'{self.client.base_url}/professions/{profession_slug(self._selected_profession)}'
            else:
                url = f'{self.client.base_url}/market'
        if url:
            webbrowser.open(url)
            self.notify(f'Opened {url}')

    # ─── Initial & Market loading ─────────────────────────────────────
    @work(exclusive=True, group='init')
    async def _load_initial(self, fresh: bool = False) -> None:
        try:
            history, juniors = await asyncio.gather(
                self.client.market_history(place=self._market_place or None, fresh=fresh),
                self.client.market_juniors(experience=self._juniors_experience or None, fresh=fresh),
            )
        except ApiError as error:
            if self._splash:
                self._splash.set_status(f'error: {error} [press any key]')
            self._base().query_one('#hud-ticker', Static).update(f'[#EF4444]{error}[/]')
            return

        self._all_professions = list(history.get('professions') or [])
        self._market_professions = list(self._all_professions)
        self._populate_professions_table()
        self._render_market_data(history, salary=None)
        self._render_juniors_data(juniors)

        open_total = int((history.get('snapshot') or {}).get('open', 0))
        jun_total = int(juniors.get('junior', 0))
        updated = str(history.get('updated') or '')
        self._ticker_counts = (open_total, jun_total, updated)
        self._render_ticker()

        if self._splash:
            self._splash.set_status(
                f'{fmt_count(open_total)} open · {fmt_count(jun_total)} junior · KZ  [press any key]'
            )
            self.set_timer(0.85, self._dismiss_splash)

    def _dismiss_splash(self) -> None:
        if self._splash and self._splash.is_current:
            self._splash.dismiss(None)

    def _end_prof_populate(self) -> None:
        self._populating_profs = False

    def _populate_professions_table(self) -> None:
        self._populating_profs = True
        table = self._base().query_one('#market-prof-table', DataTable)
        table.clear()
        needle = self._prof_filter.strip().lower()
        strings = tr(self._lang)
        all_label = str(strings['all_professions'])
        max_name = max(12, min(22, int(self.size.width * 0.30) - 18))
        rows = self._market_professions or self._all_professions
        total_open = sum(int(row.get('open', 0)) for row in rows)
        row_keys: list[str] = []
        if not needle or all_label.lower().startswith(needle) or 'all professions'.startswith(needle):
            table.add_row(all_label[:max_name], fmt_count(total_open), '', key=ALL_PROFESSIONS)
            row_keys.append(ALL_PROFESSIONS)
        for row in rows:
            canonical = str(row['profession'])
            display = local_profession(canonical, self._lang)
            if needle and needle not in canonical.lower() and needle not in display.lower():
                continue
            trimmed = display if len(display) <= max_name else display[:max_name - 1] + '…'
            delta_str, delta_color = fmt_signed(int(row.get('change', 0)))
            table.add_row(
                trimmed,
                fmt_count(row.get('open', 0)),
                Text(delta_str, style=delta_color),
                key=canonical,
            )
            row_keys.append(canonical)
        target_key = self._selected_profession or ALL_PROFESSIONS
        if target_key in row_keys:
            table.move_cursor(row=row_keys.index(target_key))
        self.call_after_refresh(self._end_prof_populate)

    def _schedule_market_load(self, immediate: bool = False, *, refresh_professions: bool = False) -> None:
        if self._market_debounce is not None:
            self._market_debounce.stop()
            self._market_debounce = None
        if immediate:
            self._load_market_view(refresh_professions=refresh_professions)
        else:
            self._market_debounce = self.set_timer(0.25, lambda: self._load_market_view(refresh_professions=refresh_professions))

    @work(exclusive=True, group='market-detail')
    async def _load_market_view(self, *, refresh_professions: bool = False) -> None:
        try:
            if self._selected_profession:
                if refresh_professions:
                    history, salary, all_hist = await asyncio.gather(
                        self.client.market_history(
                            profession=self._selected_profession,
                            place=self._market_place or None,
                            level=self._market_level or None,
                        ),
                        self.client.market_salaries(self._selected_profession),
                        self.client.market_history(
                            profession=None,
                            place=self._market_place or None,
                            level=self._market_level or None,
                        ),
                    )
                    self._market_professions = list(all_hist.get('professions') or [])
                    self._populate_professions_table()
                else:
                    history, salary = await asyncio.gather(
                        self.client.market_history(
                            profession=self._selected_profession,
                            place=self._market_place or None,
                            level=self._market_level or None,
                        ),
                        self.client.market_salaries(self._selected_profession),
                    )
            else:
                history = await self.client.market_history(
                    profession=None,
                    place=self._market_place or None,
                    level=self._market_level or None,
                )
                salary = None
                if history.get('professions') is not None:
                    self._market_professions = list(history.get('professions') or [])
                    self._populate_professions_table()
        except ApiError as error:
            self.notify(str(error), severity='error')
            return
        self._render_market_data(history, salary=salary)

    def _render_market_data(self, history: dict[str, Any], salary: dict[str, Any] | None) -> None:
        self._latest_history = history
        self._latest_salary = salary
        base = self._base()
        strings = tr(self._lang)
        snap = history.get('snapshot') or {}
        series = history.get('series') or []
        label = local_profession(self._selected_profession, self._lang) if self._selected_profession else str(strings['all_professions'])

        trend_zone = base.query_one('#market-trend-zone', Container)
        trend_zone.border_title = f'DAILY OPEN VACANCIES · {label.upper()}'

        compact_kpi = self._short or self._narrow
        upd_day = fmt_short_day(history.get('updated'), self._lang)
        base.query_one('#kpi-open', Static).update(
            _kpi_markup(str(strings['open_now']), fmt_count(snap.get('open', 0)), upd_day, accent=GREEN, compact=compact_kpi)
        )
        base.query_one('#kpi-kz', Static).update(
            _kpi_markup(str(strings['in_kz']), fmt_count(snap.get('country', 0)), 'on-site / hybrid', compact=compact_kpi)
        )
        base.query_one('#kpi-remote', Static).update(
            _kpi_markup(str(strings['remote']), fmt_count(snap.get('remote', 0)), 'open to KZ', compact=compact_kpi)
        )

        groups = (salary or {}).get('groups') or []
        if groups:
            top = groups[0]
            base.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    str(strings['median_salary']),
                    fmt_money(top['median'], top['currency']),
                    f"n={top['count']} · {fmt_count(top['p25'])}–{fmt_count(top['p75'])}",
                    compact=compact_kpi,
                )
            )
        elif self._selected_profession:
            base.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    str(strings['median_salary']),
                    'n/a',
                    f"{(salary or {}).get('with_salary', 0)} w/ salary",
                    accent=TEXT_MUTED,
                    compact=compact_kpi,
                )
            )
        else:
            base.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    str(strings['professions']),
                    str(len(self._all_professions)),
                    str(strings['select_role']),
                    compact=compact_kpi,
                )
            )

        chart_w = max(24, min(56, int(self.size.width * 0.42)))
        chart_h = 5 if self._short else 6
        base.query_one('#market-trend-chart', Static).update(pixel_line_chart(series, width=chart_w, height=chart_h))

        skills = (history.get('skills') or [])[:12]
        skill_items = [
            (skill_label(row['skill']), float(row.get('share', 0.0)), f"{round(float(row.get('share', 0.0)) * 100):>2}%")
            for row in skills
        ]
        s_lbl = 10 if self._narrow else 13
        s_bar = 9 if self._narrow else 14
        base.query_one('#market-skills-bars', Static).update(
            pixel_bars(skill_items, label_width=s_lbl, bar_width=s_bar, accent=GREEN)
        )

        # Sources & salaries panel (dynamic from snapshot['sources']!)
        sources = snap.get('sources') or {}
        ordered_sources = sorted(sources.items(), key=lambda kv: -kv[1])
        src_items = [(source_name(src), float(cnt), fmt_count(cnt)) for src, cnt in ordered_sources]
        body = Text()
        body.append('Sources\n', style='bold #A1A1AA')
        body.append_text(pixel_bars(src_items, label_width=10 if self._narrow else 12, bar_width=8 if self._narrow else 12, accent='#A1A1AA'))
        if groups:
            body.append('\n\nSalaries (monthly)\n', style='bold #A1A1AA')
            for g in groups:
                body.append(
                    f"  {fmt_money(g['median'], g['currency'])}  "
                    f"({fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})\n",
                    style=TEXT,
                )
        elif self._selected_profession:
            body.append(
                f"\n\nToo few postings state a salary ({(salary or {}).get('with_salary', 0)}).\n",
                style=TEXT_MUTED,
            )
        if ordered_sources:
            active_names = ', '.join(source_name(src) for src, _ in ordered_sources)
            body.append(f'\nActive: {active_names}.', style=TEXT_MUTED)
        base.query_one('#market-sources-body', Static).update(body)

    # ─── Juniors tab ──────────────────────────────────────────────────
    @work(exclusive=True, group='juniors')
    async def _load_juniors(self) -> None:
        try:
            data = await self.client.market_juniors(experience=self._juniors_experience or None)
        except ApiError as error:
            self.notify(str(error), severity='error')
            return
        self._render_juniors_data(data)

    def _render_juniors_data(self, data: dict[str, Any]) -> None:
        self._latest_juniors = data
        base = self._base()
        strings = tr(self._lang)
        exp = data.get('experience') or {}
        compact_kpi = self._short or self._narrow
        title_lbl = str(strings['open_juniors_plus'] if self._juniors_experience == '1-3' else strings['open_juniors'])
        base.query_one('#jkpi-open', Static).update(
            _kpi_markup(title_lbl, fmt_count(data.get('junior', 0)), f"of {fmt_count(data.get('open', 0))} open", accent=GREEN, compact=compact_kpi)
        )
        base.query_one('#jkpi-kz', Static).update(
            _kpi_markup(str(strings['in_kz']), fmt_count(data.get('in_country', 0)), f"hh 'no exp': {fmt_count(exp.get('none', 0))}", compact=compact_kpi)
        )
        base.query_one('#jkpi-remote', Static).update(
            _kpi_markup(str(strings['remote']), fmt_count(data.get('remote', 0)), 'open to KZ', compact=compact_kpi)
        )
        base.query_one('#jkpi-1-3', Static).update(
            _kpi_markup(str(strings['one_to_three']), fmt_count(exp.get('one_to_three', 0)), 'press e to toggle', compact=compact_kpi)
        )

        table = base.query_one('#juniors-prof-table', DataTable)
        table.clear()
        profs = data.get('professions') or []
        top_share = max((float(p.get('share', 0.0)) for p in profs), default=0.01) or 0.01
        max_name = 17 if self._narrow else (20 if self.size.width < 136 else 26)
        bar_cells = 5 if self._narrow else (7 if self.size.width < 136 else 10)
        for row in profs:
            canonical = str(row['profession'])
            display = local_profession(canonical, self._lang)
            trimmed = display if len(display) <= max_name else display[:max_name - 1] + '…'
            share = float(row.get('share', 0.0))
            bars = max(1, round((share / top_share) * bar_cells))
            bar_text = Text('█' * bars + '░' * (bar_cells - bars) + f' {round(share * 100):>2}%', style=GREEN)
            table.add_row(trimmed, fmt_count(row['junior']), fmt_count(row['open']), bar_text, key=canonical)
        if profs and self._juniors_selected_prof is None:
            self._juniors_selected_prof = str(profs[0]['profession'])

        skills = (data.get('skills') or [])[:10]
        skill_items = [
            (skill_label(s['skill']), float(s.get('share', 0.0)), f"{round(float(s.get('share', 0.0)) * 100):>2}%")
            for s in skills
        ]
        base.query_one('#juniors-skills-bars', Static).update(
            pixel_bars(skill_items, label_width=12 if self._narrow else 14, bar_width=12 if self._narrow else 18, accent=GREEN)
        )

        meta = Text()
        groups = (data.get('salary') or {}).get('groups') or []
        meta.append('Junior salaries (monthly)\n', style='bold #A1A1AA')
        if groups:
            for g in groups:
                meta.append(
                    f"  {fmt_money(g['median'], g['currency'])}  "
                    f"({fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})\n",
                    style=TEXT,
                )
        else:
            meta.append('  Too few postings state a salary.\n', style=TEXT_MUTED)

        companies = (data.get('companies') or [])[:6]
        if companies:
            meta.append('\nTop employers hiring juniors\n', style='bold #A1A1AA')
            comp_items = [(str(c['company']), float(c['open']), fmt_count(c['open'])) for c in companies]
            meta.append_text(pixel_bars(comp_items, label_width=15 if self._narrow else 18, bar_width=8 if self._narrow else 10, accent='#A1A1AA'))
        meta.append('\n\nTelegram digest (press t): ', style=TEXT_MUTED)
        meta.append('t.me/careerflow_live_bot?start=juniors', style=f'underline {GREEN} link {TELEGRAM_JUNIORS_URL}')
        base.query_one('#juniors-meta-body', Static).update(meta)

    # ─── Vacancies tab ────────────────────────────────────────────────
    def _update_vac_prof_pill(self) -> None:
        btn = self.query_one('#vf-prof-clear', Button)
        reset_btn = self.query_one('#vf-prof-reset', Button)
        if self._vac_profession:
            btn.label = f'{local_profession(self._vac_profession, self._lang)} (p)'
            btn.add_class('-selected')
            reset_btn.remove_class('-hidden')
        else:
            btn.label = str(tr(self._lang)['clear_prof'])
            btn.remove_class('-selected')
            reset_btn.add_class('-hidden')
        btn.refresh(layout=True)

    def _update_match_vac_btn(self) -> None:
        btn = self.query_one('#match-vac-btn', Button)
        strings = tr(self._lang)
        if self._match_selected_prof:
            role = local_profession(self._match_selected_prof, self._lang)
            btn.label = str(strings['match_vac_btn']).format(role=role)
            btn.remove_class('-hidden')
        else:
            btn.label = str(strings['match_vac_btn_default'])
            btn.add_class('-hidden')
        btn.refresh(layout=True)

    def _update_vac_sort_pill(self) -> None:
        strings = tr(self._lang)
        key = {'date': 'sort_date', 'salary': 'sort_salary', 'match': 'sort_match'}[self._vac_sort]
        btn = self.query_one('#vf-sort-btn', Button)
        btn.label = str(strings[key])
        btn.refresh(layout=True)

    @work(exclusive=True, group='vacancies')
    async def _load_vacancies(self, *, reset: bool = False, fresh: bool = False) -> None:
        offset = 0 if reset else len(self._vac_items)
        try:
            data = await self.client.market_vacancies(
                profession=self._vac_profession,
                place=self._vac_place or None,
                level=self._vac_level or None,
                offset=offset,
                limit=25,
                fresh=fresh,
            )
        except ApiError as error:
            self.notify(str(error), severity='error')
            return
        self._vac_total = int(data.get('total', 0))
        items = list(data.get('items') or [])
        self._vac_items = items if reset else [*self._vac_items, *items]
        self._render_vacancies_table()

    def _skill_overlap(self, item: dict[str, Any]) -> int:
        if not self._saved_skills:
            return 0
        user_set = {s.lower() for s in self._saved_skills}
        return sum(1 for s in (item.get('skills') or []) if str(s).lower() in user_set)

    def _render_vacancies_table(self) -> None:
        table = self.query_one('#vac-table', DataTable)
        table.clear()
        needle = self._vac_query.strip().lower()
        indexed: list[tuple[int, dict[str, Any]]] = []
        for idx, item in enumerate(self._vac_items):
            if self._vac_salary_only and not (item.get('salary_min') or item.get('salary_max')):
                continue
            hay = ' '.join(
                [str(item.get('title') or ''), str(item.get('company') or ''), ' '.join(item.get('skills') or [])]
            ).lower()
            if needle and needle not in hay:
                continue
            indexed.append((idx, item))

        if self._vac_sort == 'salary':
            indexed.sort(key=lambda pair: _salary_sort_key(pair[1]), reverse=True)
        elif self._vac_sort == 'match':
            indexed.sort(key=lambda pair: self._skill_overlap(pair[1]), reverse=True)

        # Compute column widths dynamically from terminal size so Place & Source stay visible at 100x32!
        avail = max(40, int(self.size.width * 0.56) - 6)
        place_w, src_w = 6, 11
        rest = max(20, avail - place_w - src_w - 8)
        title_w = max(14, int(rest * 0.66))
        comp_w = max(10, rest - title_w)

        first_item: dict[str, Any] | None = None
        for idx, item in indexed:
            raw_title = str(item.get('title') or '')
            raw_comp = str(item.get('company') or '—')
            title = raw_title if len(raw_title) <= title_w else raw_title[:title_w - 1] + '…'
            comp = raw_comp if len(raw_comp) <= comp_w else raw_comp[:comp_w - 1] + '…'
            place = 'KZ' if item.get('location_country') == 'KZ' else 'Rem' if self._narrow else 'Remote'
            src = source_name(item.get('source'))
            if item.get('salary_min') or item.get('salary_max'):
                title = f'$ {title}'
            table.add_row(title, comp, place, src[:src_w], key=str(idx))
            if first_item is None:
                first_item = item

        zone = self.query_one('#vac-list-zone', Vertical)
        scope = local_profession(self._vac_profession, self._lang) if self._vac_profession else str(tr(self._lang)['all_professions'])
        zone.border_title = f'VACANCIES · {scope.upper()} ({len(indexed)}/{len(self._vac_items)} loaded · {fmt_count(self._vac_total)} total)'
        if first_item:
            self._show_vacancy_detail(first_item)
        else:
            self._vac_selected = None
            self.query_one('#vac-detail-body', Static).update(str(tr(self._lang)['no_vacancies']))

    def _show_vacancy_detail(self, item: dict[str, Any]) -> None:
        self._vac_selected = item
        out = Text()
        out.append(str(item.get('title') or '') + '\n', style='bold #FAFAFA')
        meta = [
            item.get('company') or '',
            local_profession(str(item.get('profession') or ''), self._lang),
            'Kazakhstan' if item.get('location_country') == 'KZ' else 'Remote',
            item.get('seniority') or '',
        ]
        out.append(' · '.join(p for p in meta if p) + '\n\n', style=TEXT_SOFT)

        sal_min, sal_max = item.get('salary_min'), item.get('salary_max')
        cur = item.get('salary_currency') or ''
        period = item.get('salary_period') or ''
        if sal_min or sal_max:
            lo = fmt_count(sal_min) if sal_min else ''
            hi = fmt_count(sal_max) if sal_max else ''
            span = f'{lo}–{hi}' if (lo and hi and lo != hi) else (lo or hi)
            out.append('Salary: ', style=TEXT_MUTED)
            out.append(f'{span} {cur} / {period}\n', style=f'bold {GREEN}')

        skills = item.get('skills') or []
        if skills:
            user_set = {s.lower() for s in self._saved_skills}
            out.append('\nDetected skills:\n', style=TEXT_MUTED)
            if user_set:
                for i, raw in enumerate(skills):
                    has = str(raw).lower() in user_set
                    marker = '✓ ' if has else '● '
                    out.append(marker + skill_label(str(raw)), style=GREEN if has else AMBER)
                    if i + 1 < len(skills):
                        out.append(', ', style=TEXT_MUTED)
                out.append('\n')
            else:
                out.append('  ' + ', '.join(skill_label(str(s)) for s in skills) + '\n', style=TEXT)

        pub = str(item.get('published_at') or '')[:10]
        out.append(f'\nSource: {source_name(item.get("source"))}', style=TEXT_SOFT)
        if pub:
            out.append(f' · {fmt_short_day(pub, self._lang)}', style=TEXT_MUTED)
        url = str(item.get('url') or '')
        if url:
            out.append('\nURL: ', style=TEXT_MUTED)
            out.append(url, style=f'underline #A1A1AA link {url}')
        self.query_one('#vac-detail-body', Static).update(out)

    # ─── Match tab ────────────────────────────────────────────────────
    @work(exclusive=True, group='match')
    async def _run_match(self, raw_skills: str) -> None:
        skills = [s.strip() for s in raw_skills.replace(';', ',').split(',') if s.strip()]
        if not skills:
            self.notify('Enter at least one skill (comma-separated).', severity='warning')
            return
        self._saved_skills = skills
        self._config.skills = skills
        try:
            save_config(self._config)
        except OSError:
            pass
        self.query_one('#match-gap-body', Static).update('Matching against live vacancies on careerflow.live...')
        try:
            result = await self.client.recommend(skills, lang=self._lang)
        except ApiError as error:
            self.query_one('#match-gap-body', Static).update(f'[#EF4444]{error}[/]')
            return
        self._match_result = result
        scores = result.get('final_scores') or {}
        ranked = sorted(scores.items(), key=lambda kv: -float(kv[1]))
        self._match_professions = [(name, float(score)) for name, score in ranked]
        table = self.query_one('#match-table', DataTable)
        table.clear()
        bar_cells = 6 if self._narrow else 10
        max_name = 17 if self._narrow else 24
        for rank, (name, score) in enumerate(self._match_professions, start=1):
            display = local_profession(name, self._lang)
            trimmed = display if len(display) <= max_name else display[:max_name - 1] + '…'
            pct = round(score * 100)
            bars = max(0, min(bar_cells, round(score * bar_cells)))
            bar = Text('█' * bars + '░' * (bar_cells - bars), style=GREEN if rank <= 3 else '#A1A1AA')
            table.add_row(str(rank), trimmed, f'{pct}%', bar, key=name)
        if self._match_professions:
            self._show_match_gap(self._match_professions[0][0])

    def _show_match_gap(self, profession: str) -> None:
        if not self._match_result:
            return
        self._match_selected_prof = profession
        self._match_primary_url = None
        roadmaps = self._match_result.get('roadmaps_by_profession') or {}
        entry = roadmaps.get(profession) or {}
        gap_groups = entry.get('gap') or {}
        full_groups = entry.get('full') or {}
        courses_map = entry.get('roadmap_with_courses') or (
            self._match_result.get('roadmap_with_courses') if profession == self._match_result.get('top_profession') else {}
        ) or {}

        missing: list[tuple[str, str]] = [
            (cat, skill) for cat, items in gap_groups.items() for skill in (items or [])
        ]
        missing_set = {s.lower() for _, s in missing}
        matched = [
            skill for items in full_groups.values() for skill in (items or []) if skill.lower() not in missing_set
        ]

        score = float((self._match_result.get('final_scores') or {}).get(profession, 0.0))
        demand = (self._match_result.get('demand_scores') or {}).get(profession) or {}
        out = Text()
        out.append(f'{local_profession(profession, self._lang)}\n', style='bold #FAFAFA')
        out.append(f'Match score: {round(score * 100)}%', style=f'bold {GREEN}')
        if demand.get('vacancies') is not None:
            out.append(f" · {fmt_count(demand['vacancies'])} open (30d)", style=TEXT_SOFT)
        out.append('\n\n')

        if matched:
            out.append('Matched: ', style=f'bold {GREEN}')
            out.append(', '.join(skill_label(s) for s in dict.fromkeys(matched)) + '\n\n', style=TEXT)

        if missing:
            out.append(f'Missing skills ({len(missing)}):\n', style=f'bold {AMBER}')
            for cat, skill in missing[:10]:
                out.append(f'  ● {skill_label(skill)}', style=AMBER)
                if skill.lower() == 'sql':
                    practice_url = f'{self.client.base_url}/learn'
                    out.append('  ->  ', style=TEXT_MUTED)
                    out.append('SQL Practice', style=f'underline {GREEN} link {practice_url}')
                    if not self._match_primary_url:
                        self._match_primary_url = practice_url
                elif skill.lower() == 'python':
                    practice_url = f'{self.client.base_url}/learn/python'
                    out.append('  ->  ', style=TEXT_MUTED)
                    out.append('Python Practice', style=f'underline {GREEN} link {practice_url}')
                    if not self._match_primary_url:
                        self._match_primary_url = practice_url
                else:
                    skill_courses = ((courses_map.get(cat) or {}).get(skill) or {}).get('courses') or []
                    free = [c for c in skill_courses if (c.get('price_type') or '').lower() == 'free']
                    best = (free or skill_courses)[0] if (free or skill_courses) else None
                    if best:
                        raw_title = str(best.get('title') or 'Course')
                        title = raw_title if len(raw_title) <= 44 else raw_title[:43].rstrip() + '…'
                        plat = str(best.get('platform') or '')
                        url = str(best.get('course_url') or '')
                        out.append('  ->  ', style=TEXT_MUTED)
                        out.append(title, style=f'underline {TEXT} link {url}' if url else TEXT)
                        if plat:
                            out.append(f' ({plat})', style=TEXT_MUTED)
                        if not self._match_primary_url and url:
                            self._match_primary_url = url
                out.append('\n')
            if self._match_primary_url:
                out.append('\nClick any linked course or press (o) to open the first one.', style=TEXT_MUTED)
        else:
            out.append('You already cover all tracked core skills for this profession.', style=GREEN)
        self.query_one('#match-gap-body', Static).update(out)
        self._update_match_vac_btn()

    @work(exclusive=True, group='profile-skills')
    async def _load_profile_skills_for_match(self) -> None:
        self._profile_skills_checked = True
        try:
            skills = await extract_profile_skills(self.client)
        except ApiError:
            return
        if not skills:
            return
        self._saved_skills = skills
        joined = ', '.join(skills)
        with contextlib.suppress(NoMatches):
            self._base().query_one('#match-input', Input).value = joined
        if self._match_result is None:
            self._run_match(joined)

    # ─── Applications tab & tracking ──────────────────────────────────
    @work(exclusive=True, group='track-vacancy')
    async def _track_selected_vacancy(self, item: dict[str, Any]) -> None:
        if not self.client.is_authenticated:
            self.notify('Sign in first with `careerflow login`.', severity='warning')
            return
        payload: dict[str, Any]
        if item.get('source') and item.get('source_id'):
            payload = {'source': item['source'], 'source_id': str(item['source_id']), 'status': 'applied'}
        else:
            payload = {
                'title': str(item.get('title') or ''),
                'company': item.get('company'),
                'url': item.get('url'),
                'status': 'applied',
            }
        try:
            saved, created = await self.client.add_application(payload)
        except ApiError as error:
            self.notify(str(error), severity='error')
            return
        self._apps_loaded = False
        msg = f"Added to applications: {saved.get('title')}" if created else f"Already tracked: {saved.get('title')}"
        self.notify(msg)

    @work(exclusive=True, group='applications')
    async def _load_applications(self, *, fresh: bool = False) -> None:
        base = self._base()
        strings = tr(self._lang)
        if not self.client.is_authenticated:
            self._apps_items = []
            self._apps_summary = {}
            self._apps_selected = None
            base.query_one('#apps-table', DataTable).clear()
            base.query_one('#apps-detail-body', Static).update(str(strings['apps_signed_out']))
            self._sync_apps_auth_ui()
            return
        try:
            data = await self.client.list_applications(fresh=fresh)
        except ApiError as error:
            base.query_one('#apps-detail-body', Static).update(f'[{RED}]{error}[/]')
            return
        self._apps_loaded = True
        self._apps_items = list(data.get('items') or [])
        self._apps_summary = dict(data.get('summary') or {})
        self._render_applications()

    def _render_applications(self) -> None:
        base = self._base()
        strings = tr(self._lang)
        compact_kpi = self._short or self._narrow
        summary = self._apps_summary
        reached = summary.get('reached') or {}
        ans = summary.get('answer_rate')
        ans_str = f'{round(float(ans) * 100)}%' if isinstance(ans, (int, float)) else '—'
        base.query_one('#akpi-total', Static).update(
            _kpi_markup(str(strings['apps_total']), fmt_count(summary.get('total', len(self._apps_items))), compact=compact_kpi)
        )
        base.query_one('#akpi-interviews', Static).update(
            _kpi_markup(str(strings['apps_interviews']), fmt_count(reached.get('interview', 0)), accent='#3B82F6', compact=compact_kpi)
        )
        base.query_one('#akpi-offers', Static).update(
            _kpi_markup(str(strings['apps_offers']), fmt_count(reached.get('offer', 0)), accent=GREEN, compact=compact_kpi)
        )
        base.query_one('#akpi-rate', Static).update(
            _kpi_markup(str(strings['apps_answer_rate']), ans_str, compact=compact_kpi)
        )

        table = base.query_one('#apps-table', DataTable)
        table.clear()
        filtered = [
            item for item in self._apps_items
            if not self._apps_status_filter or item.get('status') == self._apps_status_filter
        ]
        title_w = 18 if self._narrow else 30
        comp_w = 12 if self._narrow else 18
        first: dict[str, Any] | None = None
        for item in filtered:
            raw_t = str(item.get('title') or '')
            raw_c = str(item.get('company') or '—')
            title = raw_t if len(raw_t) <= title_w else raw_t[:title_w - 1] + '…'
            comp = raw_c if len(raw_c) <= comp_w else raw_c[:comp_w - 1] + '…'
            st = str(item.get('status') or '')
            upd = fmt_short_day(str(item.get('updated_at') or ''), self._lang) or '—'
            table.add_row(title, comp, Text(st, style=STATUS_STYLES.get(st, TEXT)), upd, key=str(item['id']))
            if first is None:
                first = item
        zone = base.query_one('#apps-list-zone', Vertical)
        zone.border_title = f'APPLICATIONS ({len(filtered)}/{len(self._apps_items)})'
        if first:
            self._show_application_detail(first)
        else:
            self._apps_selected = None
            base.query_one('#apps-detail-body', Static).update(str(strings['apps_empty']))
            self._sync_apps_auth_ui()

    def _show_application_detail(self, item: dict[str, Any]) -> None:
        self._apps_selected = item
        out = Text()
        out.append(str(item.get('title') or '') + '\n', style='bold #FAFAFA')
        meta = [item.get('company') or '', local_profession(str(item.get('profession') or ''), self._lang)]
        out.append(' · '.join(p for p in meta if p) + '\n\n', style=TEXT_SOFT)
        st = str(item.get('status') or '')
        out.append('Status: ', style=TEXT_MUTED)
        out.append(st + '\n', style=f'bold {STATUS_STYLES.get(st, TEXT)}')
        if item.get('reason'):
            out.append(f"Reason: {item['reason']}\n", style=AMBER)
        if item.get('note'):
            out.append(f"\nNote:\n  {item['note']}\n", style=TEXT)
        skills = item.get('skills') or []
        if skills:
            out.append('\nSkills: ', style=TEXT_MUTED)
            out.append(', '.join(skill_label(str(s)) for s in skills[:10]) + '\n', style=TEXT_SOFT)
        history = item.get('history') or []
        if history:
            steps = ' → '.join(str(ev.get('status') or '') for ev in history)
            out.append(f'\nHistory: {steps}\n', style=TEXT_MUTED)
        url = str(item.get('url') or '')
        if url:
            out.append('\nURL: ', style=TEXT_MUTED)
            out.append(url, style=f'underline #A1A1AA link {url}')
        missing = (self._apps_summary.get('missing_in_rejections') or [])[:4]
        if missing:
            out.append('\n\nMissing in rejections: ', style=AMBER)
            out.append(', '.join(f"{skill_label(m['skill'])} ({m['rejections']})" for m in missing), style=TEXT_SOFT)
        self._base().query_one('#apps-detail-body', Static).update(out)
        self._sync_apps_auth_ui()
        for status_key in ('applied', 'interview', 'offer', 'rejected', 'no_response'):
            with contextlib.suppress(NoMatches):
                self._base().query_one(f'#ast-{status_key}', Button).set_class(status_key == st, '-selected')

    @work(exclusive=True, group='app-status')
    async def _update_application_status(self, app_id: str, new_status: str) -> None:
        try:
            updated = await self.client.update_application(app_id, {'status': new_status})
        except ApiError as error:
            self.notify(str(error), severity='error')
            return
        self.notify(f"Status updated: {updated.get('status')}")
        self._load_applications(fresh=True)

    # ─── Event handlers ───────────────────────────────────────────────
    @on(Button.Pressed)
    def _on_button(self, event: Button.Pressed) -> None:
        bid = event.button.id or ''
        tab_map = {
            'tab-market': 'pane-market',
            'tab-juniors': 'pane-juniors',
            'tab-vacancies': 'pane-vacancies',
            'tab-match': 'pane-match',
            'tab-applications': 'pane-applications',
        }
        if bid in tab_map:
            self.action_switch_tab(tab_map[bid])
            return

        if bid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
            self._market_place = {'mf-place-all': '', 'mf-place-kz': 'country', 'mf-place-remote': 'remote'}[bid]
            for pid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == bid, '-selected')
            self._active_table().focus()
            self._schedule_market_load(immediate=True, refresh_professions=True)
        elif bid == 'mf-level-junior':
            self._market_level = '' if self._market_level == 'junior' else 'junior'
            event.button.set_class(self._market_level == 'junior', '-selected')
            self._active_table().focus()
            self._schedule_market_load(immediate=True, refresh_professions=True)
        elif bid in ('jf-junior', 'jf-1-3'):
            self._juniors_experience = '' if bid == 'jf-junior' else '1-3'
            self.query_one('#jf-junior', Button).set_class(bid == 'jf-junior', '-selected')
            self.query_one('#jf-1-3', Button).set_class(bid == 'jf-1-3', '-selected')
            self._active_table().focus()
            self._load_juniors()
        elif bid == 'jf-telegram':
            self.action_open_telegram()
        elif bid == 'vf-prof-clear':
            self._open_profession_picker()
        elif bid == 'vf-prof-reset':
            self._vac_profession = None
            self._active_table().focus()
            self._update_vac_prof_pill()
            self._load_vacancies(reset=True)
        elif bid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
            self._vac_place = {'vf-place-all': '', 'vf-place-kz': 'country', 'vf-place-remote': 'remote'}[bid]
            for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == bid, '-selected')
            self._active_table().focus()
            self._load_vacancies(reset=True)
        elif bid == 'vf-level-junior':
            self._vac_level = '' if self._vac_level == 'junior' else 'junior'
            event.button.set_class(self._vac_level == 'junior', '-selected')
            self._active_table().focus()
            self._load_vacancies(reset=True)
        elif bid == 'vf-salary-only':
            self._vac_salary_only = not self._vac_salary_only
            event.button.set_class(self._vac_salary_only, '-selected')
            self._active_table().focus()
            self._render_vacancies_table()
        elif bid == 'vf-sort-btn':
            idx = (VAC_SORTS.index(self._vac_sort) + 1) % len(VAC_SORTS)
            self._vac_sort = VAC_SORTS[idx]
            self._update_vac_sort_pill()
            self._active_table().focus()
            self._render_vacancies_table()
        elif bid == 'vac-more-btn':
            self._load_vacancies(reset=False)
        elif bid == 'vac-track-btn':
            self.action_track_vacancy()
        elif bid in ('vac-open-btn', 'apps-open-btn'):
            self.action_open_selected()
        elif bid == 'apps-login-btn':
            self._open_login_modal()
        elif bid == 'apps-logout-btn':
            self._logout_from_tui()
        elif bid.startswith('af-'):
            target_status = '' if bid == 'af-all' else bid[3:]
            self._apps_status_filter = target_status
            for suffix in ('all', 'applied', 'interview', 'offer', 'rejected', 'no_response'):
                self.query_one(f'#af-{suffix}', Button).set_class(f'af-{suffix}' == bid, '-selected')
            self._active_table().focus()
            self._render_applications()
        elif bid.startswith('ast-'):
            if self._apps_selected:
                self._update_application_status(str(self._apps_selected['id']), bid[4:])
        elif bid == 'match-run-btn':
            self._run_match(self.query_one('#match-input', Input).value)
        elif bid == 'match-vac-btn':
            if self._match_selected_prof:
                self._open_vacancies_for(self._match_selected_prof)
        elif bid in PRESETS:
            inp = self.query_one('#match-input', Input)
            inp.value = PRESETS[bid]
            self._run_match(inp.value)

    @on(Input.Changed, '#market-prof-search')
    def _on_prof_search(self, event: Input.Changed) -> None:
        self._prof_filter = event.value
        self._populate_professions_table()

    @on(Input.Changed, '#vac-search')
    def _on_vac_search(self, event: Input.Changed) -> None:
        self._vac_query = event.value
        self._render_vacancies_table()

    @on(Input.Submitted, '#match-input')
    def _on_match_submit(self, event: Input.Submitted) -> None:
        self._run_match(event.value)
        self._active_table().focus()

    @on(DataTable.RowHighlighted, '#market-prof-table')
    def _on_market_prof_highlight(self, event: DataTable.RowHighlighted) -> None:
        if self._populating_profs:
            return
        key = event.row_key.value
        if key is None:
            return
        picked = None if key == ALL_PROFESSIONS else str(key)
        if picked != self._selected_profession:
            self._selected_profession = picked
            self._schedule_market_load(immediate=False)

    @on(DataTable.RowSelected, '#market-prof-table')
    def _on_market_prof_select(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value
        if key is None:
            return
        self._selected_profession = None if key == ALL_PROFESSIONS else str(key)
        self._schedule_market_load(immediate=True)

    @on(DataTable.RowSelected, '#juniors-prof-table')
    @on(DataTable.RowHighlighted, '#juniors-prof-table')
    def _on_juniors_prof_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is not None:
            self._juniors_selected_prof = str(key)

    @on(DataTable.RowSelected, '#vac-table')
    @on(DataTable.RowHighlighted, '#vac-table')
    def _on_vac_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is None:
            return
        idx = int(str(key))
        if 0 <= idx < len(self._vac_items):
            self._show_vacancy_detail(self._vac_items[idx])

    @on(DataTable.RowSelected, '#match-table')
    @on(DataTable.RowHighlighted, '#match-table')
    def _on_match_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is not None:
            self._show_match_gap(str(key))

    @on(DataTable.RowSelected, '#apps-table')
    @on(DataTable.RowHighlighted, '#apps-table')
    def _on_app_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is None:
            return
        found = next((item for item in self._apps_items if str(item.get('id')) == str(key)), None)
        if found:
            self._show_application_detail(found)
