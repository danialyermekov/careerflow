"""Find and check materials for the learning plans in data/learning/.

    python scripts/learning_sources.py search SQL          # Stepik courses: free or paid, learners, rating
    python scripts/learning_sources.py syllabus 63054      # sections and lessons of Stepik courses
    python scripts/learning_sources.py check sql           # every material link of a plan still opens

Stepik's public API needs no key. Its search ranks by popularity rather than by the query, so `search` keeps
courses whose title or summary mentions the query. A plan links single lessons of free, well-rated courses; a lesson that opens only after joining its (free)
course is marked `"signup": true` so the page can say a free Stepik account is needed.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import httpx

API = 'https://stepik.org/api'
PLANS = Path(__file__).resolve().parents[1] / 'data' / 'learning'
HEADERS = {'User-Agent': 'CareerFlow learning plans (https://careerflow.live)'}


def _many(client: httpx.Client, kind: str, ids: list[int]) -> list[dict]:
    found: list[dict] = []
    for start in range(0, len(ids), 30):
        response = client.get(f'{API}/{kind}', params=[('ids[]', item) for item in ids[start:start + 30]])
        response.raise_for_status()
        found += response.json()[kind]
    return found


def search(client: httpx.Client, query: str, pages: int = 3) -> None:
    ids: list[int] = []
    for page in range(1, pages + 1):
        data = client.get(f'{API}/search-results', params={'query': query, 'type': 'course', 'page': page}).json()
        ids += [row['course'] for row in data['search-results'] if row.get('course')]
        time.sleep(0.5)
    courses = _many(client, 'courses', ids)
    ratings = {row['course']: row for row in _many(client, 'course-review-summaries',
                                                   [course['review_summary'] for course in courses if course.get('review_summary')])}
    for course in sorted(courses, key=lambda item: -item['learners_count']):
        if query.lower() not in (course['title'] + (course.get('summary') or '')).lower():
            continue
        rating = ratings.get(course['id'], {})
        print(f"{course['id']:>7} {course['language']} {'paid' if course['is_paid'] else 'free'} "
              f"{course['learners_count']:>7} learners {rating.get('average') or 0:.2f} ({rating.get('count') or 0}) "
              f"updated {course['update_date'][:10]}  {course['title']}")


def syllabus(client: httpx.Client, course_ids: list[int]) -> None:
    for course_id in course_ids:
        course = client.get(f'{API}/courses/{course_id}').json()['courses'][0]
        sections = _many(client, 'sections', course['sections'])
        units = {unit['id']: unit for unit in _many(client, 'units', [unit for section in sections for unit in section['units']])}
        lessons = {lesson['id']: lesson for lesson in _many(client, 'lessons', [unit['lesson'] for unit in units.values()])}
        print(f"# {course_id} {course['title']} ({'paid' if course['is_paid'] else 'free'})")
        for section in sections:
            print(f"  {section['position']}. {section['title']}")
            for unit_id in section['units']:
                lesson = lessons.get(units[unit_id]['lesson'])
                if lesson:
                    print(f"      https://stepik.org/lesson/{lesson['id']}/step/1  {lesson['title']}")


def check(client: httpx.Client, skill: str) -> int:
    plan = json.loads((PLANS / f'{skill}.json').read_text(encoding='utf-8'))
    failures = 0
    for topic in plan['topics']:
        for item in topic['materials']:
            url = item['url']
            try:
                if url.startswith('https://stepik.org/lesson/'):
                    lesson_id = url.split('/')[4]
                    lesson = client.get(f'{API}/lessons/{lesson_id}').json()['lessons'][0]
                    if lesson.get('is_public'):
                        ok = True
                    else:  # opens after joining the course, which must stay free
                        courses = _many(client, 'courses', lesson.get('courses') or [])
                        ok = bool(item.get('signup')) and any(not course['is_paid'] for course in courses)
                else:
                    ok = client.get(url, follow_redirects=True).status_code < 400
            except (httpx.HTTPError, KeyError, IndexError, ValueError):
                ok = False
            if not ok:
                failures += 1
                print(f"BROKEN {topic['id']}: {url}")
            time.sleep(0.3)
    print(f'{failures} broken links')
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('search').add_argument('query')
    commands.add_parser('syllabus').add_argument('course_ids', nargs='+', type=int)
    commands.add_parser('check').add_argument('skill')
    args = parser.parse_args(argv)
    with httpx.Client(timeout=30, headers=HEADERS) as client:
        if args.command == 'search':
            search(client, args.query)
        elif args.command == 'syllabus':
            syllabus(client, args.course_ids)
        else:
            return check(client, args.skill)
    return 0


if __name__ == '__main__':
    sys.exit(main())
