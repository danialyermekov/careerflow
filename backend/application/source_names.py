"""The name of the site a posting is on, as people see it. hh is one source with two sites, told apart by the link."""
from urllib.parse import urlparse

_LABELS = {'freehire': 'freehire.me', 'himalayas': 'Himalayas', 'remoteok': 'Remote OK'}


def source_display(source: str | None, url: str | None, country: str) -> str:
    low = (source or '').strip().lower()
    if low == 'hh':
        if url:
            host = (urlparse(str(url)).hostname or '').lower().removeprefix('www.')
            if host.endswith('hh.ru'):
                return 'hh.ru'
            if host.endswith('hh.kz'):
                return 'hh.kz'
        return 'hh.ru' if country == 'RU' else 'hh.kz'
    return _LABELS.get(low, source or 'unknown')
