"""What people do on the site, in Chromium: these paths cross the page, the API and the database, so no unit test sees them."""
import json
import os
import re
import time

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


@pytest.fixture
def page(browser, server):
    context = browser.new_context(base_url=server, locale='ru-RU', viewport={'width': 1280, 'height': 900})
    context.add_init_script("localStorage.setItem('lang', 'ru')")
    context.route(lambda url: not url.startswith(server), lambda route: route.abort())  # fonts, analytics: nothing leaves the machine
    opened = context.new_page()
    errors: list[str] = []
    opened.on('pageerror', lambda error: errors.append(str(error)))
    yield opened
    context.close()
    assert errors == []


def sign_in(page, token: str) -> None:
    """The session Supabase leaves in the browser after its login page."""
    session = {'access_token': token, 'refresh_token': 'r', 'token_type': 'bearer', 'expires_in': 9999,
               'expires_at': int(time.time()) + 9999, 'user': user_of(token)}
    page.evaluate("session => localStorage.setItem('sb-build-fixture-auth-token', session)", json.dumps(session))


def test_a_guests_result_stays_after_signing_in(page):
    page.goto('/#profile')
    field = page.get_by_role('combobox').first
    for skill in ('питон', 'SQL'):
        field.fill(skill)
        field.press('Enter')
    field.fill('эксель')  # left in the field: it counts too
    page.locator('button[type=submit]').click()
    page.wait_for_url(re.compile(r'#results/'), timeout=60_000)
    result = page.url
    expect(page.get_by_role('heading', name='Аналитик данных').first).to_be_visible(timeout=15_000)
    sign_in(page, 'user-guest')
    with page.expect_response(re.compile(r'/recommendation/[^/]+/claim')) as claim:
        page.reload()
    assert claim.value.status == 200
    page.reload()
    expect(page.get_by_role('heading', name='Аналитик данных').first).to_be_visible(timeout=15_000)
    assert page.url == result


def test_the_russian_market_stays_russian_through_its_links(page):
    page.goto('/ru/market')
    with page.expect_response(re.compile(r'/market/history.*country=RU')):
        page.get_by_role('button', name='Россия', exact=True).click()
    page.get_by_role('link', name='Аналитик данных').first.click()
    page.wait_for_url(re.compile(r'/professions/data-analyst\?country=ru'))
    expect(page.locator('main')).to_contain_text('₽')
    expect(page.locator('main')).not_to_contain_text('₸')
    expect(page.locator('a[href^="https://hh.ru/vacancy/"]').first).to_be_visible()


def test_a_saved_search_of_the_account_opens_its_market(page, server):
    created = httpx.post(f'{server}/account/searches', headers={'Authorization': 'Bearer user-searches'}, json={
        'name': 'Аналитик Москва', 'filters': {'country': 'RU', 'profession': 'Data Analyst', 'city': 'moscow', 'fresh_days': 30}})
    assert created.status_code == 201 and created.json()['open'] > 0
    page.goto('/')
    sign_in(page, 'user-searches')
    page.goto('/#account')
    page.reload()
    link = page.locator('a[href*="/market?country=ru"]').first
    expect(link).to_be_visible(timeout=15_000)
    with page.expect_response(re.compile(r'/market/vacancies\?(?=.*country=RU)(?=.*city=moscow)')) as listing:
        page.goto(link.get_attribute('href'))
    assert listing.value.json()['total'] == created.json()['open']


def test_a_query_that_never_ends_does_not_hang_the_practice(page):
    page.goto('/ru/learn')
    page.locator('textarea').first.fill('WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t) SELECT count(*) FROM t')
    page.get_by_role('button', name='Выполнить').first.click()
    expect(page.locator('main')).to_contain_text('Остановлено через', timeout=30_000)
