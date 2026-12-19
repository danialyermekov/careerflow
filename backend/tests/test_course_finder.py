import threading

from infrastructure.ml import course_finder as course_finder_module
from infrastructure.ml.course_finder import CourseFinderService


def make_course_finder(monkeypatch):
    def fake_generate_roadmap(profession, student_raw_skills, profession_profile):
        return {
            "gap": {
                "libraries": ["pytorch"],
            },
            "full": {
                "libraries": ["pytorch"],
            },
        }

    service = CourseFinderService.__new__(CourseFinderService)
    service._cache_lock = threading.Lock()
    service._course_cache = {}
    service.profession_profiles = {
        "Machine Learning Engineer": {
            "libraries": ["pytorch"],
        }
    }
    service._find_courses_en = lambda skill, *args, **kwargs: [{"title": f"{skill} English course"}]
    service._find_courses_ru = lambda skill, *args, **kwargs: [{"title": f"{skill} Russian course"}]

    monkeypatch.setattr(course_finder_module, "generate_roadmap", fake_generate_roadmap)
    return service


def test_english_interface_uses_english_courses(monkeypatch):
    service = make_course_finder(monkeypatch)

    roadmap, full_roadmap = service.get_roadmap_with_courses(
        profession="Machine Learning Engineer",
        student_skills=["python"],
        lang="en",
    )

    assert full_roadmap == {"libraries": ["pytorch"]}
    assert roadmap["libraries"]["pytorch"]["courses"][0]["title"] == "pytorch English course"


def test_russian_interface_uses_russian_courses(monkeypatch):
    service = make_course_finder(monkeypatch)

    roadmap, _ = service.get_roadmap_with_courses(
        profession="Machine Learning Engineer",
        student_skills=["python"],
        lang="ru",
    )

    assert roadmap["libraries"]["pytorch"]["courses"][0]["title"] == "pytorch Russian course"


def test_kazakh_interface_reuses_russian_courses(monkeypatch):
    service = make_course_finder(monkeypatch)

    roadmap, _ = service.get_roadmap_with_courses(
        profession="Machine Learning Engineer",
        student_skills=["python"],
        lang="kk",
    )

    assert roadmap["libraries"]["pytorch"]["courses"][0]["title"] == "pytorch Russian course"


def test_courses_are_found_by_skill_name_in_title_or_topic_not_in_passing():
    finder = CourseFinderService()

    def title(skill, lang='ru'):
        return (finder.find_courses(skill, lang) or [{'title': ''}])[0]['title'].lower()

    assert '1с' in title('1c') or '1c:' in title('1c')  # not the "JNCIS part 1C" networking course
    assert 'javascript' not in title('java') and 'java' in title('java')
    assert 'siemens' not in title('siem')
    assert 'c++' in title('c++')
    assert title('r', 'en') and ' r' in title('r', 'en') + ' '
    assert finder.find_courses('stakeholder management') == []  # nothing fits: no course rather than a wrong one


def test_ambiguous_skills_need_context():
    from infrastructure.ml.course_finder import skill_pattern
    import re
    def matches(skill, text):
        return re.search(skill_pattern(skill), text) is not None
    assert matches('1c', 'программист 1с: предприятие 8.3') and not matches('1c', 'jncis part 1c - ospf')
    assert matches('go', "google's go (golang) programming language") and not matches('go', 'go from zero to hero in excel')
    assert matches('java', 'java для начинающих') and not matches('java', 'погружение в javascript')
    assert matches('c', 'c programming: language foundations') and not matches('c', 'программирование на языке c++')
    assert matches('kafka', 'apache kafka для начинающих') and not matches('kafka', 'kafkaesque stories')


def test_course_finder_does_not_require_pandas_or_numpy():
    import subprocess
    import sys
    from pathlib import Path

    backend_dir = Path(__file__).resolve().parents[1]
    code = (
        'import sys; '
        'from infrastructure.ml.course_finder import CourseFinderService; '
        'finder = CourseFinderService(); '
        'assert finder.find_courses("python", "ru"); '
        'assert "pandas" not in sys.modules and "numpy" not in sys.modules'
    )
    proc = subprocess.run([sys.executable, '-c', code], cwd=str(backend_dir), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_course_cache_is_bounded(monkeypatch):
    service = make_course_finder(monkeypatch)
    monkeypatch.setattr(course_finder_module, 'MAX_COURSE_CACHE', 3)
    for idx in range(6):
        service.find_courses(f'skill-{idx}', 'en')
    assert len(service._course_cache) == 3

