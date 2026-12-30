"""Employers that the sources write under several names.

`domain.postings.company_group_key` joins spellings of one name: case, legal forms, a domain. It cannot know that EPAM and EPAM
Systems are one employer, so those are listed here, by names seen in the collected postings. Only the same legal employer:
Halyk Finance and Freedom Pay are companies of their own and stay apart.

This joins employers where they are counted. Whether two postings are copies of one job is decided without it.
"""
from collections.abc import Iterable

from domain.postings import company_group_key

SAME_EMPLOYER: tuple[tuple[str, ...], ...] = (
    ('EPAM Systems', 'EPAM'),
    ('Andersen', 'Andersen Lab'),
    ('Сбер', 'Сбербанк', 'ПАО Сбербанк', 'Sber', 'Sberbank'),
    ('Halyk Bank', 'Halyk', 'Народный банк Казахстана'),
    ('Freedom Bank', 'Freedom Bank Kazakhstan'),
)
_KEYS = {company_group_key(name): company_group_key(names[0]) for names in SAME_EMPLOYER for name in names}


def employer_key(company: str | None) -> str:
    """One key for every name of an employer; '' without a name."""
    key = company_group_key(company)
    return _KEYS.get(key, key)


def employers_open(rows: Iterable[dict]) -> dict[str, int]:
    """How many of the postings each employer has, by `employer_key`."""
    counts: dict[str, int] = {}
    for row in rows:
        if key := employer_key(row.get('company')):
            counts[key] = counts.get(key, 0) + 1
    return counts
