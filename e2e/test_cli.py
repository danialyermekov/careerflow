"""The careerflow command people already have installed, against this server: a change of the API must not break it.

E2E_CLI is the command to run; without it the released version is taken from PyPI with uvx."""
import json
import os
import shlex
import subprocess

import httpx
import pytest

CLI = shlex.split(os.environ.get('E2E_CLI') or 'uvx --from careerflow-cli careerflow')


@pytest.fixture(scope='module')
def careerflow(server, tmp_path_factory):
    home = tmp_path_factory.mktemp('home')
    env = {**os.environ, 'XDG_CONFIG_HOME': str(home / 'config'), 'XDG_CACHE_HOME': str(home / 'cache'), 'CAREERFLOW_NO_UPDATE_CHECK': '1',
           'CAREERFLOW_NO_CACHE': '1', 'PYTHON_KEYRING_BACKEND': 'keyring.backends.fail.Keyring', 'UV_CACHE_DIR': str(home / 'uv')}

    def run(*argv: str) -> dict:
        done = subprocess.run([*CLI, '--api-url', server, *argv, '--json'], env=env, capture_output=True, text=True, timeout=240)
        assert done.returncode == 0, f'careerflow {shlex.join(argv)}\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}'
        return json.loads(done.stdout)
    run.config = home / 'config' / 'careerflow'
    return run


def test_market_commands_agree_with_the_api(careerflow, server):
    for country in ('kz', 'ru'):
        listing = careerflow('vacancies', '--profession', 'da', '--country', country, '--limit', '50')
        live = httpx.get(f'{server}/market/vacancies', params={'profession': 'Data Analyst', 'country': country.upper(), 'limit': 1}).json()
        assert listing['total'] == live['total'] == 30
    rich = careerflow('vacancies', '--profession', 'da', '--country', 'ru', '--min-salary', '200k', '--limit', '50')['items']
    assert rich and all(item['salary_currency'] == 'RUB' and item['salary_min'] >= 200_000 for item in rich)


@pytest.mark.parametrize('argv', [
    ('market',), ('salaries', 'da'), ('skills', 'da'), ('companies', 'da'), ('cities', 'da'), ('compare', 'da', 'be'),
    ('juniors',), ('match', 'python, sql, excel'), ('trend', 'da', '--days', '7'), ('me', '--skills', 'python, sql'),
], ids=lambda argv: argv[0])
def test_command_answers(careerflow, argv):
    assert careerflow(*argv)


def test_a_device_signs_in_and_tracks_an_application(careerflow, server):
    web = {'Authorization': 'Bearer user-cli'}
    start = httpx.post(f'{server}/cli/auth/start', json={}).json()
    assert httpx.post(f'{server}/cli/auth/approve', headers=web, json={'user_code': start['user_code']}).status_code == 200
    token = httpx.post(f'{server}/cli/auth/poll', json={'device_code': start['device_code']}).json()['token']
    assert httpx.delete(f'{server}/account', headers={'Authorization': f'Bearer {token}'}).status_code == 403
    careerflow.config.mkdir(parents=True, exist_ok=True)
    (careerflow.config / 'credentials.json').write_text(json.dumps({server: token}))
    httpx.post(f'{server}/applications', headers=web, json={'title': 'Data Analyst', 'company': 'Kaspi'})
    assert [item['company'] for item in careerflow('applications')['items']] == ['Kaspi']
