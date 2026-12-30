from __future__ import annotations

import html
import io
import re
import zipfile
import zlib
from collections.abc import Iterator

from domain.skill_labels import skill_label
from domain.skill_synonyms import NOT_KNOWN, synonym_skills
from ingestion.classify import SKILL_PATTERNS, extract_skills, profession_for_title


MAX_DOCX_XML = 5 * 1024 * 1024
MAX_TEXT = 200_000  # characters, about 60 full pages: the rest is not a resume, and searching it takes minutes
_OLE_MAGIC = b'\xd0\xcf\x11\xe0'  # the container of the old binary .doc
_DOCX_BREAK = re.compile(r'</w:p>|<w:(?:br|tab|cr)\b[^<>]*>')
_XML_TAG = re.compile(r'<[^<>]+>')

ROLE_LINES = 80  # the wanted job stands near the top, the last place of work soon after it
_JOB_FIELD = re.compile(r'^(?:желаемая\s+)?(?:должность|позиция|position|title|desired\s+(?:position|job)|лауазым\w*)\s*:\s*', re.IGNORECASE)
# Job titles in Kazakh, as the rules for vacancies know them in Russian. Only resumes are read with these: a new rule for
# vacancies would change what the market counts.
_KAZAKH_TITLES = tuple((re.compile(pattern, re.IGNORECASE), title) for pattern, title in (
    (r'(?:деректер|мәлімет\w*)\s+(?:аналитигі|талдаушы\w*)', 'аналитик данных'),
    (r'бизнес[\s-](?:аналитигі|талдаушы\w*)', 'бизнес-аналитик'),
    (r'жүйе(?:лік)?\s+әкімші\w*', 'системный администратор'),
    (r'ақпараттық\s+қауіпсіздік\s+(?:маманы|инженері)', 'специалист по информационной безопасности'),
    (r'(?:бағдарламашы|әзірлеуші)\w*', 'разработчик'),
))
_JOB_WORD = re.compile(r'разработчик|программист|инженер|аналитик|менеджер|руководител|дизайнер|админ|специалист|тестировщик|архитектор|девопс|верстальщик'
                       r'|\b(?:developer|engineer|analyst|scientist|manager|designer|administrator|admin|architect|tester|programmer|specialist|devops|qa)\b', re.IGNORECASE)
_WRAPPED = re.compile(r'(?<=[^\n]{60})(?<![.!?;:])\n(?=\S)')  # a PDF breaks a long sentence where the line ends
_SENTENCE_END = re.compile(r'\n|(?<=[.!?;])\s|\s[•·▪]\s')

# What a resume lists as skills. Only lists are read for the ones the site does not know: a word of a sentence can be anything.
_SKILLS_HEADING = re.compile(r'навык|стек|технологи|инструмент|библиотек|фреймворк|язык\w*\s+программ|дағды|кітапхана|\b(?:programming|skills?|stack|technolog\w+|tools|libraries|frameworks)\b', re.IGNORECASE)
_OTHER_HEADING = re.compile(r'опыт|образовани|проект|курс|сертификат|язык|о себе|обо мне|контакт|достижени|интерес|тәжірибе|білім|жоба|тіл'
                            r'|\b(?:experience|employment|education|projects?|courses|certific\w+|languages|summary|about|contacts?|interests'
                            r'|hobbies|achievements|awards|references|publications)\b', re.IGNORECASE)
_LABEL = re.compile(r'^([^:,]{1,40}):\s*(?!//)')
_BETWEEN = re.compile(r'[,;|•·▪()]|\s[-–—/]\s|\s(?:и|and|және)\s')
# Tools are written in Latin letters here, also in a Russian resume. How well, how long and how one works with people is not a tool.
_NOT_A_TOOL = re.compile(r'[@:]|://|www\.|\.(?:com|kz|ru|io|me|org|net)\b|^\W*\d|\b(?:years?|months?|level|advanced|intermediate|basics?|beginner|junior|middle'
                         r'|senior|expert|proficient|fluent|native|knowledge|experience|etc|other|english|russian|kazakh|german|[abc][12]'
                         r'|team\s?work|team\s+player|communicati\w+|leadership|management|problem.solving|thinking|creativity|responsib\w+|adaptab\w+'
                         r'|learn\w*|skills?|soft|hard|tools|libraries|frameworks|languages|databases)\b', re.IGNORECASE)
_ITEM_WORDS, _ITEM_LENGTH = 3, 30
_SECTION_LINES = 40
_ITEMS_CHECKED = 400  # each is searched for every skill the site knows
UNKNOWN_SHOWN = 15


class UnreadableResume(ValueError):
    """The file itself cannot be read: damaged, encrypted or of a format the parser does not know."""


def _docx_text(content: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive, archive.open('word/document.xml') as document:
            xml = document.read(MAX_DOCX_XML + 1)  # a small archive can unpack to gigabytes
    except (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError, OSError, EOFError, zlib.error) as error:
        raise UnreadableResume('not a Word document') from error
    if len(xml) > MAX_DOCX_XML:
        raise UnreadableResume('the document is too large')
    return html.unescape(_XML_TAG.sub('', _DOCX_BREAK.sub('\n', xml.decode('utf-8', errors='ignore'))))


def _pdf_text(content: bytes) -> str:
    from infrastructure import pdf_text
    try:
        return pdf_text.read(content)
    except ValueError as error:
        raise UnreadableResume(str(error)) from error


def extract_text_from_upload(filename: str, content: bytes) -> str:
    lower_name = filename.lower()
    if lower_name.endswith(".pdf") or content[:4] == b"%PDF":
        return _pdf_text(content)
    if lower_name.endswith(".docx") or content[:4] == b"PK\x03\x04":
        return _docx_text(content)
    if content[:4] == _OLE_MAGIC:
        raise UnreadableResume('old .doc format')

    # Without its byte order mark UTF-16 "decodes" almost any cp1251 file into nonsense.
    encodings = ("utf-16",) if content[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1251")
    for encoding in encodings:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="ignore")


def resume_skills(text: str) -> list[str]:
    """Skills the site knows, named as people write them. The vacancy classifier finds them, so a resume and a vacancy
    that say the same thing get the same skill."""
    found = set(extract_skills(text))
    found.update(synonym_skills(text))
    return [skill_label(skill) for skill in SKILL_PATTERNS if skill in found]


def resume_role(lines: list[str]) -> str:
    """The profession of the first line that reads as a job title, by the rules that sort vacancies; '' without one."""
    for line in lines[:ROLE_LINES]:
        title = _JOB_FIELD.sub('', line)
        for pattern, russian in _KAZAKH_TITLES:
            title = pattern.sub(russian, title)
        # A title is short and names a person ("Вела учёт в 1С" does not); a line with a colon or a list ("Kubernetes, Docker, CI/CD") tells of something else.
        if ':' not in title and title.count(',') < 2 and len(title.split()) <= 7 and _JOB_WORD.search(title) and (role := profession_for_title(title)):
            return role
    return ''


def _lines(text: str) -> list[str]:
    return [line for part in _SENTENCE_END.split(text) if (line := ' '.join(part.split()))]


def _skill_lists(lines: list[str]) -> Iterator[tuple[list[str], bool]]:
    """The short items of every line that is a list, and whether the resume itself calls them skills."""
    section = 0  # how many more lines belong to a heading that stands on its own line
    for line in lines:
        label = _LABEL.match(line)
        heading = label[1] if label else line if len(line.split()) <= 3 and not _BETWEEN.search(line) else ''
        named = bool(_SKILLS_HEADING.search(heading))
        if named and (not label or label.end() == len(line)):
            section = _SECTION_LINES
            continue
        if named and line.endswith(','):
            section = 2  # the list goes on in the next line
        if not named and _OTHER_HEADING.search(heading):
            section = 0
            continue
        items = [item for part in _BETWEEN.split(line[label.end():] if label else line) if (item := part.strip(' \t.*•-–—"«»'))]
        if items and all(len(item.split()) <= _ITEM_WORDS + 1 for item in items):
            yield items, named or section > 0
        else:
            section = 0
        section = max(0, section - 1)


def unknown_skills(lines: list[str]) -> list[str]:
    """What the resume lists among its skills and the site does not know, as it is written there."""
    unknown: dict[str, str] = {}
    checked = 0
    for items, named in _skill_lists(lines):
        if not named and len(items) < 3:
            continue
        found = []
        known = 0
        for item in items:
            if checked >= _ITEMS_CHECKED or len(unknown) + len(found) >= UNKNOWN_SHOWN:
                break
            checked += 1
            if resume_skills(item):
                known += 1
            elif re.search('[a-z]', item, re.IGNORECASE) and len(item) <= _ITEM_LENGTH and not _NOT_A_TOOL.search(item):
                found.append(item)
        if named or known * 2 >= len(items):  # a list of mostly known skills needs no heading
            for item in found:
                unknown.setdefault(item.lower(), item)
        if checked >= _ITEMS_CHECKED or len(unknown) >= UNKNOWN_SHOWN:
            break
    return list(unknown.values())


def parse_resume_text(text: str) -> dict:
    text = re.sub(r' ?\n ?', '\n', re.sub(r'[^\S\n]+', ' ', (text or '')[:MAX_TEXT]))
    known_lines = [line for line in _lines(text) if not NOT_KNOWN.search(line)]
    return {
        # "Хочу изучить Go", "опыта с Java нет": such a sentence names a skill the person does not have.
        "skills": resume_skills(' '.join(line for line in _lines(_WRAPPED.sub(' ', text)) if not NOT_KNOWN.search(line))),
        "unknown": unknown_skills(known_lines),
        "role": resume_role(_lines(text)),
        "text_preview": ' '.join(text.split())[:1200],
    }
