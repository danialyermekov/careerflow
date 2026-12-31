"""What people do on the site, in Chromium: these paths cross the page, the API and the database, so no unit test sees them."""
import csv
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from conftest import user_of

playwright = pytest.importorskip('playwright.sync_api')
expect = playwright.expect


@pytest.fixture(scope='session')
def browser():
    with playwright.sync_playwright() as instance:
        chromium = instance.chromium.launch(executable_path=os.environ.get('E2E_CHROMIUM') or None)
        yield chromium
        chromium.close()


@contextmanager
def visitor(browser, server, **device):
    context = browser.new_context(base_url=server, locale='ru-RU', **device)
    context.add_init_script("localStorage.setItem('lang', 'ru')")
    context.route(lambda url: not url.startswith(server), lambda route: route.abort())  # fonts, analytics: nothing leaves the machine
    opened = context.new_page()
    errors: list[str] = []
    opened.on('pageerror', lambda error: errors.append(str(error)))
    opened.on('console', lambda message: errors.append(message.text) if 'Content Security Policy' in message.text else None)
    yield opened
    context.close()
    assert errors == []


@pytest.fixture
def page(browser, server):
    with visitor(browser, server, viewport={'width': 1280, 'height': 900}) as opened:
        yield opened


@pytest.fixture
def phone(browser, server):
    with visitor(browser, server, viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True) as opened:
        yield opened


def open_home(page) -> None:
    """The home page moves itself from / to /ru once its texts are there. Playwright takes that for the arrival of a goto()
    started meanwhile, and the next step then runs on the old page."""
    page.goto('/')
    expect(page).to_have_url(re.compile(r'/ru$'), timeout=15_000)


def sign_in(page, token: str) -> None:
    """The session Supabase leaves in the browser after its login page."""
    session = {'access_token': token, 'refresh_token': 'r', 'token_type': 'bearer', 'expires_in': 9999,
               'expires_at': int(time.time()) + 9999, 'user': user_of(token)}
    page.evaluate("session => localStorage.setItem('sb-build-fixture-auth-token', session)", json.dumps(session))


def recommend(page, address: str = '/#profile') -> str:
    """Fills the form and returns the address of the result."""
    page.goto(address)
    field = page.locator('input[role=combobox]')
    for skill in ('питон', 'SQL'):
        field.fill(skill)
        field.press('Enter')
    field.fill('эксель')  # left in the field: it counts too
    page.locator('button[type=submit]').click()
    page.wait_for_url(re.compile(r'#results/'), timeout=60_000)
    return page.url


def test_a_guests_result_stays_after_signing_in(page):
    result = recommend(page)
    expect(page.get_by_role('heading', name='Аналитик данных').first).to_be_visible(timeout=15_000)
    sign_in(page, 'user-guest')
    with page.expect_response(re.compile(r'/recommendation/[^/]+/claim')) as claim:
        page.reload()
    assert claim.value.status == 200
    page.reload()
    expect(page.get_by_role('heading', name='Аналитик данных').first).to_be_visible(timeout=15_000)
    assert page.url.split('#')[1] == result.split('#')[1]


def test_how_the_place_is_calculated_opens_on_the_screen(page, phone):
    for screen in (page, phone):
        recommend(screen)
        screen.locator('button[aria-haspopup=dialog]', has_text='Как считается').click()
        window = screen.locator('[role=dialog][aria-labelledby=formula-dialog-title]')
        expect(window).to_be_in_viewport(ratio=1)
        screen.keyboard.press('Escape')
        expect(window).to_have_count(0)


def test_the_russian_market_stays_russian_through_its_links(page):
    page.goto('/ru/market')
    with page.expect_response(re.compile(r'/market/history.*country=RU')):
        page.get_by_role('button', name='Россия', exact=True).click()
    page.get_by_role('link', name='Аналитик данных').first.click()
    page.wait_for_url(re.compile(r'/professions/data-analyst\?country=ru'))
    expect(page.locator('main')).to_contain_text('₽')
    expect(page.locator('main')).not_to_contain_text('₸')
    expect(page.locator('a[href^="https://hh.ru/vacancy/"]').first).to_be_visible()


def test_a_result_for_russia_shows_russian_vacancies(page):
    recommend(page, '/ru?country=ru#profile')
    vacancies = page.locator('section[aria-labelledby=vacancy-matches-title]')
    expect(vacancies).to_contain_text('для работы из России', timeout=15_000)
    expect(vacancies.locator('a[href^="https://hh.ru/vacancy/"]').first).to_be_visible()
    expect(vacancies.locator('a[href^="https://hh.kz/"]')).to_have_count(0)


def test_a_saved_search_of_the_account_opens_its_market(page, server):
    created = httpx.post(f'{server}/account/searches', headers={'Authorization': 'Bearer user-searches'}, json={
        'name': 'Аналитик Москва', 'filters': {'country': 'RU', 'profession': 'Data Analyst', 'city': 'moscow', 'fresh_days': 30}})
    assert created.status_code == 201 and created.json()['open'] > 0
    open_home(page)
    sign_in(page, 'user-searches')
    page.goto('/#account')
    page.reload()
    link = page.locator('a[href*="/market?country=ru"]').first
    expect(link).to_be_visible(timeout=15_000)
    with page.expect_response(re.compile(r'/market/vacancies\?(?=.*country=RU)(?=.*city=moscow)')) as listing:
        page.goto(link.get_attribute('href'))
    assert listing.value.json()['total'] == created.json()['open']


def test_a_level_of_a_profession_opens_its_vacancies(page):
    page.goto('/ru/professions/data-analyst')
    row = page.locator('[aria-labelledby=market-levels] tbody tr').filter(has=page.get_by_role('link', name='Middle'))
    count = row.locator('td').first.inner_text()
    row.get_by_role('link').click()
    expect(page.get_by_label('Уровень')).to_have_value('middle')
    expect(page.locator('dd').first).to_have_text(count)


def test_a_skill_leads_from_the_market_to_its_vacancies(page):
    page.goto('/ru/market')
    page.locator('[aria-labelledby=market-skills] tbody').get_by_role('link', name='SQL', exact=True).click()
    page.wait_for_url(re.compile(r'/ru/skills/sql$'))
    expect(page.get_by_role('heading', level=1)).to_contain_text('SQL')
    count = page.locator('dd').first
    expect(count).to_be_visible()
    asked = int(re.sub(r'\D', '', count.inner_text()))
    assert asked > 0
    level = page.locator('[aria-labelledby=market-levels]').get_by_role('link', name='Middle')
    with page.expect_response(re.compile(r'/market/vacancies\?(?=.*skill=sql)(?=.*level=middle)')) as listing:
        level.click()
    assert 0 < listing.value.json()['total'] <= asked
    assert all('sql' in row['skills'] for row in listing.value.json()['items'] if len(row['skills']) < 6)
    expect(page.locator('[aria-labelledby=market-vacancies]').get_by_role('button', name=re.compile('SQL'))).to_be_visible()


def test_the_sidebar_is_the_same_on_the_market_and_leads_back_to_the_plan(page):
    page.goto('/ru')
    page.get_by_role('button', name=re.compile('демо', re.I)).first.click()
    page.wait_for_url(re.compile('#results/'))
    result = page.url
    sidebar = page.get_by_role('complementary', name='CareerFlow')
    sidebar.get_by_role('link', name='Зарплаты').click()
    page.wait_for_url(re.compile(r'/ru/salaries$'))
    expect(sidebar.get_by_role('link', name='Зарплаты')).to_have_attribute('aria-current', 'page')
    sidebar.get_by_role('link', name='План обучения').click()
    expect(page.get_by_role('tab', name='План обучения')).to_have_attribute('aria-selected', 'true')
    assert page.url.split('#')[1] == result.split('#')[1]


def test_a_city_leads_from_the_market_to_its_vacancies(page):
    page.goto('/ru/market')
    page.get_by_role('navigation', name='Разделы рынка').get_by_role('link', name='Города').click()
    page.wait_for_url(re.compile(r'/ru/cities$'))
    row = page.locator('[aria-labelledby=cities-list] tbody tr').first
    expect(row.locator('td').first).to_have_text(re.compile(r'\d'))
    row.get_by_role('link').click()
    page.wait_for_url(re.compile(r'/ru/cities/[a-z]+$'))
    slug = page.url.rsplit('/', 1)[1]
    count = page.locator('dd').first
    expect(count).to_be_visible()
    here = int(re.sub(r'\D', '', count.inner_text()))
    assert here > 0
    with page.expect_response(re.compile(rf'/market/vacancies\?(?=.*city={slug})(?=.*profession=)')) as listing:
        page.locator('[aria-labelledby=city-professions]').get_by_role('link').first.click()
    found = listing.value.json()
    assert 0 < found['total'] <= here and {row['location_city'] for row in found['items']} == {slug}
    expect(page.locator('#market-vacancies')).to_be_in_viewport()  # not at the numbers of the whole market


def test_salaries_are_compared_for_a_level(page):
    page.goto('/ru/market')
    page.get_by_role('navigation', name='Разделы рынка').get_by_role('link', name='Зарплаты').click()
    page.wait_for_url(re.compile(r'/ru/salaries$'))
    card = page.locator('[aria-labelledby=salaries-professions]')
    everyone = card.locator('tbody tr')
    expect(everyone.first).to_be_visible()
    before = everyone.count()
    card.get_by_role('button', name='Middle').click()
    expect(card.get_by_role('button', name='Middle')).to_have_attribute('aria-pressed', 'true')
    assert everyone.count() <= before
    page.locator('[aria-labelledby=salaries-cities]').get_by_role('link').first.click()
    page.wait_for_url(re.compile(r'/ru/cities/[a-z]+$'))


def test_a_strangers_script_in_a_page_does_not_run(browser, server):
    context = browser.new_context(base_url=server)
    page = context.new_page()
    page.goto('/market')
    assert page.evaluate("document.documentElement.dataset.theme") in ('light', 'dark')  # the page's own inline script ran
    page.evaluate("""() => {
        const image = document.createElement('div')
        image.innerHTML = '<img src="/none.png" onerror="window.stolen = 1">'
        const script = document.createElement('script')
        script.textContent = 'window.stolen = 2'
        document.body.append(image, script)
    }""")
    page.wait_for_timeout(300)
    assert page.evaluate('window.stolen') is None
    context.close()


def test_a_query_that_never_ends_does_not_hang_the_practice(page):
    page.goto('/ru/learn')
    page.locator('textarea').first.fill('WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t) SELECT count(*) FROM t')
    page.get_by_role('button', name='Выполнить').first.click()
    expect(page.locator('main')).to_contain_text('Остановлено через', timeout=30_000)


def test_an_application_goes_from_the_market_to_the_tracker(page):
    open_home(page)
    sign_in(page, 'user-applications')
    page.goto('/ru/market')
    row = page.locator('[aria-labelledby="market-vacancies"] li').first
    title = row.get_by_role('link').first.inner_text()
    row.get_by_role('button', name='Отметить отклик').click()
    row.get_by_role('link', name='Отклик отмечен').click()
    tracked = page.get_by_role('listitem').filter(has=page.get_by_role('link', name=title, exact=True))
    with page.expect_response(re.compile(r'/applications/')) as saved:
        tracked.get_by_label('Статус').select_option('interview')
    assert saved.value.ok
    tracked.get_by_role('button', name='Заметка', exact=True).click()
    tracked.get_by_role('textbox').fill('Созвон в пятницу')
    tracked.get_by_role('button', name='Сохранить заметку').click()
    expect(tracked.get_by_role('button', name='Сохранить заметку')).to_be_disabled()
    page.reload()
    expect(tracked.get_by_label('Статус')).to_have_value('interview', timeout=15_000)
    expect(tracked.get_by_role('textbox')).to_have_value('Созвон в пятницу')
    page.on('dialog', lambda dialog: dialog.accept())
    tracked.get_by_role('button', name='Удалить').click()
    expect(tracked).to_have_count(0)
    page.reload()
    expect(page.get_by_role('heading', level=1)).to_be_visible(timeout=15_000)
    expect(tracked).to_have_count(0)


def test_a_finished_step_of_the_plan_is_kept_in_the_account(page, browser, server):
    open_home(page)
    sign_in(page, 'user-plan')
    page.reload()
    result = recommend(page)
    page.get_by_role('tab', name='План обучения').click()
    step = page.locator('[data-skill]').get_by_role('checkbox').first
    expect(step).to_be_visible(timeout=15_000)
    skill = step.get_attribute('aria-label')
    with page.expect_response(re.compile(r'/recommendation/[^/]+/progress$')) as saved:
        step.click()  # the step moves to the finished ones, so check() would look at the next one
    assert saved.value.ok
    # Another computer: nothing in the browser but the sign-in.
    with visitor(browser, server, viewport={'width': 1280, 'height': 900}) as other:
        open_home(other)
        sign_in(other, 'user-plan')
        other.goto(result)
        other.reload()
        other.get_by_role('tab', name='План обучения').click()
        expect(other.get_by_role('checkbox', name=skill, exact=True)).to_be_checked(timeout=15_000)


def test_the_plan_prints_with_its_vacancies(page):
    recommend(page)
    expect(page.get_by_role('heading', name='Аналитик данных').first).to_be_visible(timeout=15_000)
    page.get_by_role('button', name='Ещё', exact=True).click()
    with page.expect_popup() as popup:
        page.get_by_role('button', name='Скачать PDF').click()
    printed = popup.value.locator('body')
    expect(printed).to_contain_text('Аналитик данных')
    expect(printed.locator('.rm-skill').first).to_be_visible()
    expect(printed.locator('.job a[href^="https://hh.kz/vacancy/"]').first).to_be_visible()


def test_the_exported_file_has_every_vacancy_of_the_filter(page):
    page.goto('/ru/market')
    with page.expect_response(re.compile(r'/market/vacancies\?(?=.*profession=Data)')) as listing:
        page.get_by_label('Профессия').first.select_option('Data Analyst')
    page.get_by_role('button', name='Скачать', exact=True).click()
    with page.expect_download() as download:
        page.get_by_role('button', name='CSV (Excel)').click()
    text = Path(download.value.path()).read_text(encoding='utf-8-sig')
    rows = list(csv.reader(text.splitlines(), delimiter=';' if ';' in text.splitlines()[0] else ','))
    assert len(rows) - 1 == listing.value.json()['total'] > 20  # more than the page shows


PAGES = ('', 'market', 'juniors', 'professions', 'professions/data-analyst', 'skills', 'skills/sql', 'cities', 'cities/almaty', 'salaries', 'tools', 'learn', 'about', 'feedback')


@pytest.mark.parametrize('path', PAGES)
def test_a_page_fits_a_phone(phone, path):
    phone.goto(f'/ru/{path}'.rstrip('/'))
    phone.wait_for_load_state('networkidle')
    expect(phone.get_by_role('heading', level=1).first).to_be_visible()
    assert phone.evaluate('document.documentElement.scrollWidth') <= 390


def test_the_phone_menu_leads_to_vacancies_above_the_tables(phone):
    phone.goto('/ru')
    phone.get_by_role('navigation').first.get_by_role('button', expanded=False).click()
    phone.get_by_role('link', name='Рынок', exact=True).first.click()
    vacancies = phone.locator('[aria-labelledby="market-vacancies"]')
    expect(vacancies.locator('li').first).to_be_visible(timeout=15_000)
    tables = phone.locator('[aria-labelledby="market-professions"]')
    expect(tables).to_be_visible()
    assert vacancies.bounding_box()['y'] < tables.bounding_box()['y']


def test_every_column_of_the_cities_is_in_reach_on_a_phone(phone):
    phone.goto('/ru/cities')
    last = phone.locator('table thead th').last
    expect(phone.locator('table tbody td').first).not_to_be_empty()
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport(ratio=0.9)
    expect(phone.locator('table thead th').first).to_be_in_viewport(ratio=0.9)  # the city stays in place
    assert phone.evaluate('document.documentElement.scrollWidth') == 390


@pytest.mark.parametrize('width', [1280, 390])
def test_the_page_comes_before_the_numbers_for_search_engines(browser, server, width):
    context = browser.new_context(base_url=server, java_script_enabled=False, viewport={'width': width, 'height': 844})
    page = context.new_page()
    page.goto('/ru/professions')
    heading, summary = page.locator('main h1').bounding_box(), page.locator('.marketSummary').bounding_box()
    assert heading['y'] < 300 < summary['y']
    context.close()


def test_the_open_tab_and_the_language_survive_a_refresh(page):
    recommend(page, '/ru#profile')
    expect(page).to_have_url(re.compile(r'/ru#results/'))
    page.get_by_role('tab', name='План обучения').click()
    expect(page.locator('#plan-now-title')).to_be_visible()
    page.reload()
    expect(page.locator('#plan-now-title')).to_be_visible()
    expect(page).to_have_url(re.compile(r'/ru#results/'))


def test_a_newcomer_goes_from_a_profession_to_a_plan_from_zero(page):
    page.goto('/ru#profile')
    page.get_by_label('Целевая профессия').select_option('Data Analyst')
    page.get_by_role('link', name='Посмотреть профессию: Аналитик данных').click()
    page.wait_for_url(re.compile(r'/ru/professions/data-analyst$'))
    page.get_by_role('button', name='Навыков нет: план с нуля').first.click()
    page.wait_for_url(re.compile('#results/'))
    expect(page.get_by_role('tab', name='План обучения')).to_have_attribute('aria-selected', 'true')
    heading = page.get_by_role('heading', name='План с нуля: Аналитик данных')
    expect(heading).to_be_visible()
    expect(page.locator('[data-skill]').first).to_be_visible(timeout=15_000)
    page.reload()
    expect(heading).to_be_visible(timeout=15_000)
    page.locator('#results-panel').get_by_role('button', name='Добавить навыки').click()
    expect(page.get_by_label('Целевая профессия')).to_have_value('Data Analyst')
    # Back from the plan is the profession it was asked on.
    page.go_back()
    expect(heading).to_be_visible(timeout=15_000)
    page.go_back()
    expect(page.get_by_role('heading', level=1)).to_contain_text('Аналитик данных')
