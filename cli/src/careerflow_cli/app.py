"""CareerFlow multi-zone pixel TUI powered by Textual and careerflow.live."""
import webbrowser
from typing import Any, ClassVar

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.events import Click, Key
from textual.screen import Screen
from textual.widgets import Button, ContentSwitcher, DataTable, Footer, Input, Static

from careerflow_cli import __version__
from careerflow_cli.api import ApiError, CareerFlowClient, source_name
from careerflow_cli.art import render_splash_logo
from careerflow_cli.charts import (
    AMBER,
    GREEN,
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

ALL_PROFESSIONS = '__all__'
PRESETS: dict[str, str] = {
    'preset-data': 'python, sql, pandas, power bi, statistics',
    'preset-backend': 'python, sql, fastapi, postgresql, docker, git',
    'preset-frontend': 'javascript, typescript, react, html, css, git',
    'preset-qa': 'manual testing, sql, postman, selenium, jira, git',
}


def _kpi_markup(label: str, value: str, sub: str = '', accent: str = TEXT) -> Text:
    out = Text()
    out.append(label.upper() + '\n', style=TEXT_MUTED)
    out.append(value, style=f'bold {accent}')
    if sub:
        out.append('\n' + sub, style=TEXT_SOFT)
    return out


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

    def set_status(self, message: str) -> None:
        self._status_text = message
        if self.is_mounted:
            self.query_one('#splash-status', Static).update(message)

    def on_key(self, event: Key) -> None:
        event.stop()
        self.dismiss(None)

    def on_click(self, event: Click) -> None:
        event.stop()
        self.dismiss(None)


class CareerFlowApp(App[None]):
    """Multi-zone CareerFlow terminal dashboard."""

    CSS_PATH = 'styles.tcss'
    TITLE = 'CareerFlow Terminal'
    BINDINGS: ClassVar[list[Binding]] = [
        Binding('1', 'switch_tab("pane-market")', 'Market'),
        Binding('2', 'switch_tab("pane-juniors")', 'Juniors'),
        Binding('3', 'switch_tab("pane-vacancies")', 'Vacancies'),
        Binding('4', 'switch_tab("pane-match")', 'Match'),
        Binding('o', 'open_selected', 'Open URL'),
        Binding('e', 'toggle_experience', '1-3 yrs'),
        Binding('r', 'refresh_data', 'Refresh'),
        Binding('q', 'quit', 'Quit'),
    ]

    def __init__(
        self,
        *,
        client: CareerFlowClient | None = None,
        api_url: str | None = None,
        show_splash: bool = True,
        initial_tab: str = 'pane-market',
    ) -> None:
        super().__init__()
        self._owns_client = client is None
        self.client = client or CareerFlowClient(base_url=api_url)
        self._show_splash = show_splash
        self._initial_tab = initial_tab
        self._splash: SplashScreen | None = None

        # Market tab state
        self._all_professions: list[dict[str, Any]] = []
        self._selected_profession: str | None = None
        self._market_place: str = ''
        self._market_level: str = ''
        self._prof_filter: str = ''

        # Juniors tab state
        self._juniors_experience: str = ''

        # Vacancies tab state
        self._vac_place: str = ''
        self._vac_level: str = ''
        self._vac_query: str = ''
        self._vac_items: list[dict[str, Any]] = []
        self._vac_total: int = 0
        self._vac_selected: dict[str, Any] | None = None

        # Match tab state
        self._match_result: dict[str, Any] | None = None
        self._match_professions: list[tuple[str, float]] = []
        self._match_selected_prof: str | None = None
        self._match_primary_url: str | None = None

    def compose(self) -> ComposeResult:
        with Horizontal(id='hud'):
            yield Static('[bold #FAFAFA]▀▄ CF[/]  CAREERFLOW', id='hud-brand')
            with Horizontal(id='hud-tabs'):
                yield Button('[1] MARKET', id='tab-market', classes='tab-btn -active')
                yield Button('[2] JUNIORS', id='tab-juniors', classes='tab-btn')
                yield Button('[3] VACANCIES', id='tab-vacancies', classes='tab-btn')
                yield Button('[4] MATCH', id='tab-match', classes='tab-btn')
            yield Static('loading...', id='hud-ticker')

        with ContentSwitcher(initial=self._initial_tab, id='switcher'):
            # ─── TAB 1: MARKET ────────────────────────────────────────
            with Container(id='pane-market', classes='tab-pane'):
                with Horizontal(classes='split-h'):
                    with Vertical(id='market-prof-zone', classes='zone col-left-narrow') as prof_zone:
                        prof_zone.border_title = 'PROFESSIONS'
                        yield Input(placeholder='Filter professions...', id='market-prof-search')
                        yield DataTable(id='market-prof-table', cursor_type='row')
                    with Vertical(classes='col-right-wide'):
                        with Horizontal(classes='toolbar'):
                            yield Button('All places', id='mf-place-all', classes='pill -active')
                            yield Button('Kazakhstan', id='mf-place-kz', classes='pill')
                            yield Button('Remote', id='mf-place-remote', classes='pill')
                            yield Button('Junior only', id='mf-level-junior', classes='pill')
                        with Horizontal(classes='kpi-row'):
                            yield Static(_kpi_markup('Open now', '—'), id='kpi-open', classes='kpi-tile')
                            yield Static(_kpi_markup('In Kazakhstan', '—'), id='kpi-kz', classes='kpi-tile')
                            yield Static(_kpi_markup('Remote', '—'), id='kpi-remote', classes='kpi-tile')
                            yield Static(_kpi_markup('Median salary', '—'), id='kpi-salary', classes='kpi-tile kpi-tile-last')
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
                    yield Button('Juniors only', id='jf-junior', classes='pill -active')
                    yield Button('Plus 1-3 years (hh.kz)', id='jf-1-3', classes='pill')
                with Horizontal(classes='kpi-row'):
                    yield Static(_kpi_markup('Open to juniors', '—'), id='jkpi-open', classes='kpi-tile')
                    yield Static(_kpi_markup('In Kazakhstan', '—'), id='jkpi-kz', classes='kpi-tile')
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
                with Horizontal(classes='toolbar'):
                    yield Input(placeholder='Filter title, company, or skill...', id='vac-search')
                    yield Button('All', id='vf-place-all', classes='pill -active')
                    yield Button('KZ', id='vf-place-kz', classes='pill')
                    yield Button('Remote', id='vf-place-remote', classes='pill')
                    yield Button('Junior', id='vf-level-junior', classes='pill')
                    yield Button('Load more', id='vac-more-btn', classes='pill')
                with Horizontal(classes='split-h'):
                    with Vertical(id='vac-list-zone', classes='zone col-vac-list') as vlist_zone:
                        vlist_zone.border_title = 'OPEN VACANCIES'
                        yield DataTable(id='vac-table', cursor_type='row')
                    with VerticalScroll(id='vac-detail-zone', classes='zone col-vac-detail') as vdet_zone:
                        vdet_zone.border_title = 'POSTING INSPECTOR'
                        yield Static('Select a vacancy to inspect.', id='vac-detail-body')
                        yield Button('Open original posting (o)', id='vac-open-btn', classes='action-btn')

            # ─── TAB 4: MATCH ─────────────────────────────────────────
            with Container(id='pane-match', classes='tab-pane'):
                with Horizontal(classes='toolbar'):
                    yield Input(placeholder='Your skills (e.g. python, sql, fastapi, docker)...', id='match-input')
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
                        yield Static(
                            'Enter your skills above or pick a preset to run live profession matching via careerflow.live.',
                            id='match-gap-body',
                        )

        yield Footer()

    def on_mount(self) -> None:
        self._init_tables()
        if self._show_splash:
            self._splash = SplashScreen()
            self.push_screen(self._splash)
        self._load_initial()

    async def on_unmount(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def _init_tables(self) -> None:
        prof_table = self.query_one('#market-prof-table', DataTable)
        prof_table.add_columns('Profession', 'Open', 'Δ')

        j_table = self.query_one('#juniors-prof-table', DataTable)
        j_table.add_columns('Profession', 'Junior', 'Open', 'Share')

        v_table = self.query_one('#vac-table', DataTable)
        v_table.add_columns('Title', 'Company', 'Place', 'Source')

        m_table = self.query_one('#match-table', DataTable)
        m_table.add_columns('#', 'Profession', 'Fit', 'Bar')

    # ─── Navigation & global bindings ─────────────────────────────────
    def action_switch_tab(self, pane_id: str) -> None:
        switcher = self.query_one('#switcher', ContentSwitcher)
        switcher.current = pane_id
        mapping = {
            'pane-market': 'tab-market',
            'pane-juniors': 'tab-juniors',
            'pane-vacancies': 'tab-vacancies',
            'pane-match': 'tab-match',
        }
        for pid, btn_id in mapping.items():
            self.query_one(f'#{btn_id}', Button).set_class(pid == pane_id, '-active')
        if pane_id == 'pane-vacancies' and not self._vac_items:
            self._load_vacancies(reset=True)

    def action_refresh_data(self) -> None:
        self.client.clear_cache()
        self.notify('Refreshing live data from careerflow.live...')
        self._load_initial(fresh=True)
        if self.query_one('#switcher', ContentSwitcher).current == 'pane-vacancies':
            self._load_vacancies(reset=True, fresh=True)

    def action_toggle_experience(self) -> None:
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-juniors':
            return
        next_exp = '' if self._juniors_experience == '1-3' else '1-3'
        self._juniors_experience = next_exp
        self.query_one('#jf-junior', Button).set_class(next_exp == '', '-active')
        self.query_one('#jf-1-3', Button).set_class(next_exp == '1-3', '-active')
        self._load_juniors()

    def action_open_selected(self) -> None:
        pane = self.query_one('#switcher', ContentSwitcher).current
        url: str | None = None
        if pane == 'pane-vacancies' and self._vac_selected:
            url = self._vac_selected.get('url')
        elif pane == 'pane-match' and self._match_primary_url:
            url = self._match_primary_url
        elif pane == 'pane-juniors':
            suffix = '?experience=1-3' if self._juniors_experience == '1-3' else ''
            url = f'{self.client.base_url}/juniors{suffix}'
        elif pane == 'pane-market':
            url = f'{self.client.base_url}/market'
        if url:
            webbrowser.open(url)
            self.notify(f'Opened {url}')

    # ─── Initial & Market loading ─────────────────────────────────────
    @work(exclusive=True, group='init')
    async def _load_initial(self, fresh: bool = False) -> None:
        try:
            history = await self.client.market_history(fresh=fresh)
            juniors = await self.client.market_juniors(experience=self._juniors_experience or None, fresh=fresh)
        except ApiError as error:
            if self._splash and self._splash.is_current:
                self._splash.set_status(f'error: {error} [press any key]')
            self.query_one('#hud-ticker', Static).update(f'[#EF4444]{error}[/]')
            return

        self._all_professions = list(history.get('professions') or [])
        self._populate_professions_table()
        self._render_market_data(history, salary=None)
        self._render_juniors_data(juniors)

        open_total = fmt_count((history.get('snapshot') or {}).get('open', 0))
        jun_total = fmt_count(juniors.get('junior', 0))
        updated = history.get('updated') or ''
        self.query_one('#hud-ticker', Static).update(
            f'[bold #16A34A]{open_total}[/] OPEN · [bold #FAFAFA]{jun_total}[/] JUNIOR · KZ {updated}'
        )
        if self._splash and self._splash.is_current:
            self._splash.set_status(f'{open_total} open · {jun_total} junior · KZ  [press any key]')
            self.set_timer(0.85, self._dismiss_splash)

    def _dismiss_splash(self) -> None:
        if self._splash and self._splash.is_current:
            self._splash.dismiss(None)

    def _populate_professions_table(self) -> None:
        table = self.query_one('#market-prof-table', DataTable)
        table.clear()
        needle = self._prof_filter.strip().lower()
        total_open = sum(int(row.get('open', 0)) for row in self._all_professions)
        if not needle or 'all' in needle:
            table.add_row('All professions', fmt_count(total_open), '', key=ALL_PROFESSIONS)
        for row in self._all_professions:
            name = str(row['profession'])
            if needle and needle not in name.lower():
                continue
            delta_str, delta_color = fmt_signed(int(row.get('change', 0)))
            table.add_row(
                name,
                fmt_count(row.get('open', 0)),
                Text(delta_str, style=delta_color),
                key=name,
            )

    @work(exclusive=True, group='market-detail')
    async def _load_market_view(self) -> None:
        try:
            history = await self.client.market_history(
                profession=self._selected_profession,
                place=self._market_place or None,
                level=self._market_level or None,
            )
            salary = (
                await self.client.market_salaries(self._selected_profession)
                if self._selected_profession
                else None
            )
        except ApiError as error:
            self.notify(str(error), severity='error')
            return
        self._render_market_data(history, salary=salary)

    def _render_market_data(self, history: dict[str, Any], salary: dict[str, Any] | None) -> None:
        snap = history.get('snapshot') or {}
        series = history.get('series') or []
        label = self._selected_profession or 'All IT professions'

        trend_zone = self.query_one('#market-trend-zone', Container)
        trend_zone.border_title = f'DAILY OPEN VACANCIES · {label.upper()}'

        self.query_one('#kpi-open', Static).update(
            _kpi_markup('Open now', fmt_count(snap.get('open', 0)), history.get('updated') or '', accent=GREEN)
        )
        self.query_one('#kpi-kz', Static).update(
            _kpi_markup('In Kazakhstan', fmt_count(snap.get('country', 0)), 'on-site / hybrid')
        )
        self.query_one('#kpi-remote', Static).update(
            _kpi_markup('Remote', fmt_count(snap.get('remote', 0)), 'open to KZ')
        )

        groups = (salary or {}).get('groups') or []
        if groups:
            top = groups[0]
            self.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    'Median / month',
                    fmt_money(top['median'], top['currency']),
                    f"n={top['count']} · {fmt_count(top['p25'])}–{fmt_count(top['p75'])}",
                )
            )
        elif self._selected_profession:
            self.query_one('#kpi-salary', Static).update(
                _kpi_markup('Median / month', 'n/a', f"{(salary or {}).get('with_salary', 0)} with salary", accent=TEXT_MUTED)
            )
        else:
            self.query_one('#kpi-salary', Static).update(
                _kpi_markup('Professions', str(len(self._all_professions)), 'select a role')
            )

        self.query_one('#market-trend-chart', Static).update(pixel_line_chart(series, width=48, height=7))

        skills = (history.get('skills') or [])[:12]
        skill_items = [
            (skill_label(row['skill']), float(row.get('share', 0.0)), f"{round(float(row.get('share', 0.0)) * 100):>2}%")
            for row in skills
        ]
        self.query_one('#market-skills-bars', Static).update(
            pixel_bars(skill_items, label_width=13, bar_width=14, accent=GREEN)
        )

        # Sources & salaries panel
        sources = snap.get('sources') or {}
        src_items = [
            (source_name(src), float(cnt), fmt_count(cnt))
            for src, cnt in sorted(sources.items(), key=lambda kv: -kv[1])
        ]
        body = Text()
        body.append('Sources\n', style='bold #A1A1AA')
        body.append_text(pixel_bars(src_items, label_width=12, bar_width=12, accent='#A1A1AA'))
        if groups:
            body.append('\n\nStated salaries (monthly)\n', style='bold #A1A1AA')
            for g in groups:
                body.append(
                    f"  {fmt_money(g['median'], g['currency'])}  "
                    f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})\n",
                    style=TEXT,
                )
        elif self._selected_profession:
            body.append(
                f"\n\nToo few postings state a salary ({(salary or {}).get('with_salary', 0)}).\n",
                style=TEXT_MUTED,
            )
        body.append('\nSources: hh.kz, freehire.me, Himalayas, Remote OK.', style=TEXT_MUTED)
        self.query_one('#market-sources-body', Static).update(body)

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
        exp = data.get('experience') or {}
        title_lbl = 'Juniors + 1-3 yrs' if self._juniors_experience == '1-3' else 'Open to juniors'
        self.query_one('#jkpi-open', Static).update(
            _kpi_markup(title_lbl, fmt_count(data.get('junior', 0)), f"of {fmt_count(data.get('open', 0))} open", accent=GREEN)
        )
        self.query_one('#jkpi-kz', Static).update(
            _kpi_markup('In Kazakhstan', fmt_count(data.get('in_country', 0)), f"hh 'no exp': {fmt_count(exp.get('none', 0))}")
        )
        self.query_one('#jkpi-remote', Static).update(
            _kpi_markup('Remote', fmt_count(data.get('remote', 0)), 'open to KZ')
        )
        self.query_one('#jkpi-1-3', Static).update(
            _kpi_markup('1-3 yrs on hh.kz', fmt_count(exp.get('one_to_three', 0)), 'press e to toggle')
        )

        table = self.query_one('#juniors-prof-table', DataTable)
        table.clear()
        profs = data.get('professions') or []
        top_share = max((float(p.get('share', 0.0)) for p in profs), default=0.01) or 0.01
        for row in profs:
            share = float(row.get('share', 0.0))
            bars = max(1, round((share / top_share) * 10))
            bar_text = Text('█' * bars + '░' * (10 - bars) + f' {round(share * 100):>2}%', style=GREEN)
            table.add_row(str(row['profession']), fmt_count(row['junior']), fmt_count(row['open']), bar_text)

        skills = (data.get('skills') or [])[:10]
        skill_items = [
            (skill_label(s['skill']), float(s.get('share', 0.0)), f"{round(float(s.get('share', 0.0)) * 100):>2}%")
            for s in skills
        ]
        self.query_one('#juniors-skills-bars', Static).update(
            pixel_bars(skill_items, label_width=14, bar_width=18, accent=GREEN)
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
            meta.append_text(pixel_bars(comp_items, label_width=18, bar_width=10, accent='#A1A1AA'))
        meta.append('\n\nWeekly digest: t.me/careerflow_live_bot?start=juniors', style=TEXT_MUTED)
        self.query_one('#juniors-meta-body', Static).update(meta)

    # ─── Vacancies tab ────────────────────────────────────────────────
    @work(exclusive=True, group='vacancies')
    async def _load_vacancies(self, *, reset: bool = False, fresh: bool = False) -> None:
        offset = 0 if reset else len(self._vac_items)
        try:
            data = await self.client.market_vacancies(
                profession=self._selected_profession,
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

    def _render_vacancies_table(self) -> None:
        table = self.query_one('#vac-table', DataTable)
        table.clear()
        needle = self._vac_query.strip().lower()
        shown = 0
        first_item: dict[str, Any] | None = None
        for idx, item in enumerate(self._vac_items):
            hay = ' '.join(
                [str(item.get('title') or ''), str(item.get('company') or ''), ' '.join(item.get('skills') or [])]
            ).lower()
            if needle and needle not in hay:
                continue
            place = 'KZ' if item.get('location_country') == 'KZ' else 'Remote'
            table.add_row(
                str(item.get('title') or '')[:32],
                str(item.get('company') or '—')[:16],
                place,
                source_name(item.get('source')),
                key=str(idx),
            )
            if first_item is None:
                first_item = item
            shown += 1
        zone = self.query_one('#vac-list-zone', Vertical)
        scope = self._selected_profession or 'All professions'
        zone.border_title = f'OPEN VACANCIES · {scope.upper()} ({shown}/{fmt_count(self._vac_total)})'
        if first_item:
            self._show_vacancy_detail(first_item)
        else:
            self._vac_selected = None
            self.query_one('#vac-detail-body', Static).update('No vacancies match the current filters.')

    def _show_vacancy_detail(self, item: dict[str, Any]) -> None:
        self._vac_selected = item
        out = Text()
        out.append(str(item.get('title') or '') + '\n', style='bold #FAFAFA')
        meta = [
            item.get('company') or '',
            item.get('profession') or '',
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
            out.append('\nDetected skills:\n', style=TEXT_MUTED)
            out.append('  ' + ', '.join(skill_label(s) for s in skills) + '\n', style=TEXT)

        pub = str(item.get('published_at') or '')[:10]
        out.append(f'\nSource: {source_name(item.get("source"))}', style=TEXT_SOFT)
        if pub:
            out.append(f' · published {pub}', style=TEXT_MUTED)
        out.append('\nURL: ', style=TEXT_MUTED)
        out.append(str(item.get('url') or ''), style='#A1A1AA')
        self.query_one('#vac-detail-body', Static).update(out)

    # ─── Match tab ────────────────────────────────────────────────────
    @work(exclusive=True, group='match')
    async def _run_match(self, raw_skills: str) -> None:
        skills = [s.strip() for s in raw_skills.replace(';', ',').split(',') if s.strip()]
        if not skills:
            self.notify('Enter at least one skill (comma-separated).', severity='warning')
            return
        self.query_one('#match-gap-body', Static).update('Matching against live vacancies on careerflow.live...')
        try:
            result = await self.client.recommend(skills, lang='en')
        except ApiError as error:
            self.query_one('#match-gap-body', Static).update(f'[#EF4444]{error}[/]')
            return
        self._match_result = result
        scores = result.get('final_scores') or {}
        ranked = sorted(scores.items(), key=lambda kv: -float(kv[1]))
        self._match_professions = [(name, float(score)) for name, score in ranked]
        table = self.query_one('#match-table', DataTable)
        table.clear()
        for rank, (name, score) in enumerate(self._match_professions, start=1):
            pct = round(score * 100)
            bars = max(0, min(10, round(score * 10)))
            bar = Text('█' * bars + '░' * (10 - bars), style=GREEN if rank <= 3 else '#A1A1AA')
            table.add_row(str(rank), name, f'{pct}%', bar, key=name)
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
        out.append(f'{profession}\n', style='bold #FAFAFA')
        out.append(f'Match score: {round(score * 100)}%', style=f'bold {GREEN}')
        if demand.get('vacancies') is not None:
            out.append(f" · {fmt_count(demand['vacancies'])} open vacancies (30d)", style=TEXT_SOFT)
        out.append('\n\n')

        if matched:
            out.append('Matched skills: ', style=f'bold {GREEN}')
            out.append(', '.join(skill_label(s) for s in dict.fromkeys(matched)) + '\n\n', style=TEXT)

        if missing:
            out.append(f'Missing skills ({len(missing)}):\n', style=f'bold {AMBER}')
            for cat, skill in missing[:10]:
                out.append(f'  ● {skill_label(skill)}', style=AMBER)
                skill_courses = ((courses_map.get(cat) or {}).get(skill) or {}).get('courses') or []
                free = [c for c in skill_courses if (c.get('price_type') or '').lower() == 'free']
                best = (free or skill_courses)[0] if (free or skill_courses) else None
                if best:
                    title = str(best.get('title') or 'Course')[:50]
                    plat = str(best.get('platform') or '')
                    out.append(f'  ->  {title}', style=TEXT)
                    if plat:
                        out.append(f' ({plat})', style=TEXT_MUTED)
                    if not self._match_primary_url and best.get('course_url'):
                        self._match_primary_url = str(best['course_url'])
                out.append('\n')
            if self._match_primary_url:
                out.append('\nPress [o] to open the first recommended course in your browser.', style=TEXT_MUTED)
        else:
            out.append('You already cover all tracked core skills for this profession.', style=GREEN)
        self.query_one('#match-gap-body', Static).update(out)

    # ─── Event handlers ───────────────────────────────────────────────
    @on(Button.Pressed)
    def _on_button(self, event: Button.Pressed) -> None:
        bid = event.button.id or ''
        tab_map = {
            'tab-market': 'pane-market',
            'tab-juniors': 'pane-juniors',
            'tab-vacancies': 'pane-vacancies',
            'tab-match': 'pane-match',
        }
        if bid in tab_map:
            self.action_switch_tab(tab_map[bid])
            return

        if bid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
            self._market_place = {'mf-place-all': '', 'mf-place-kz': 'country', 'mf-place-remote': 'remote'}[bid]
            for pid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == bid, '-active')
            self._load_market_view()
        elif bid == 'mf-level-junior':
            self._market_level = '' if self._market_level == 'junior' else 'junior'
            event.button.set_class(self._market_level == 'junior', '-active')
            self._load_market_view()
        elif bid in ('jf-junior', 'jf-1-3'):
            self._juniors_experience = '' if bid == 'jf-junior' else '1-3'
            self.query_one('#jf-junior', Button).set_class(bid == 'jf-junior', '-active')
            self.query_one('#jf-1-3', Button).set_class(bid == 'jf-1-3', '-active')
            self._load_juniors()
        elif bid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
            self._vac_place = {'vf-place-all': '', 'vf-place-kz': 'country', 'vf-place-remote': 'remote'}[bid]
            for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == bid, '-active')
            self._load_vacancies(reset=True)
        elif bid == 'vf-level-junior':
            self._vac_level = '' if self._vac_level == 'junior' else 'junior'
            event.button.set_class(self._vac_level == 'junior', '-active')
            self._load_vacancies(reset=True)
        elif bid == 'vac-more-btn':
            self._load_vacancies(reset=False)
        elif bid == 'vac-open-btn':
            self.action_open_selected()
        elif bid == 'match-run-btn':
            self._run_match(self.query_one('#match-input', Input).value)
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

    @on(DataTable.RowSelected, '#market-prof-table')
    @on(DataTable.RowHighlighted, '#market-prof-table')
    def _on_market_prof_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is None:
            return
        picked = None if key == ALL_PROFESSIONS else str(key)
        if picked != self._selected_profession:
            self._selected_profession = picked
            self._load_market_view()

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
