"""Maintainer-only usage report: how many visitors reached each step of the product.

    python usage_report.py --days 7
"""
import argparse
from datetime import timedelta

from application.usage import funnel
from infrastructure import database


def report(days: int) -> str:
    result = funnel(database.list_usage_events(database.now() - timedelta(days=days)))
    lines = [f'Last {days} days, unique visitors per step '
             f"({result['excluded']} with no page view left out):"]
    first = result['steps'][0][1] or 1
    lines += [f'  {name:<18} {count:>6}  {count / first:>6.0%}' for name, count in result['steps']]
    lines.append('Page views: ' + ', '.join(f'{page} {count}' for page, count in result['pages']) or '-')
    for name, top in result['details'].items():
        lines.append(f'{name}: ' + ', '.join(f'{detail} {count}' for detail, count in top))
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--days', type=int, default=7)
    print(report(parser.parse_args().days))
