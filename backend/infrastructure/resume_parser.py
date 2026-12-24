from __future__ import annotations

import html
import io
import re
import zipfile
import zlib
from itertools import islice

from domain.skill_labels import skill_label
from domain.skill_synonyms import synonym_skills
from ingestion.classify import SKILL_PATTERNS, extract_skills


MAX_DOCX_XML = 5 * 1024 * 1024
MAX_TEXT = 200_000  # characters, about 60 full pages: the rest is not a resume, and searching it takes minutes
MAX_PDF_PAGES = 100
_OLE_MAGIC = b'\xd0\xcf\x11\xe0'  # the container of the old binary .doc
_DOCX_BREAK = re.compile(r'</w:p>|<w:(?:br|tab|cr)\b[^>]*>')
_XML_TAG = re.compile(r'<[^>]+>')

ROLE_RULES: tuple[tuple[str, str], ...] = (
    ("Data Scientist", r"\bdata\s+scientist\b"),
    ("Data Analyst", r"\bdata\s+analyst\b"),
    ("Data Engineer", r"\bdata\s+engineer\b"),
    ("Business Analyst", r"\bbusiness\s+analyst\b"),
    ("Machine Learning Engineer", r"\b(machine\s+learning|ml)\s+engineer\b"),
    ("Software Engineer", r"\bsoftware\s+engineer\b"),
    ("Cloud Engineer", r"\bcloud\s+engineer\b"),
    ("Frontend Developer", r"\bfront[-\s]?end\s+developer\b"),
    ("Backend Developer", r"\bback[-\s]?end\s+developer\b"),
    ("Full Stack Developer", r"\bfull[-\s]?stack\s+developer\b"),
)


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
    try:
        import fitz
    except ImportError as exc:
        raise RuntimeError("PDF parsing requires pymupdf. Install backend dependencies with `pip install .` or run Docker build.") from exc

    try:
        with fitz.open(stream=content, filetype="pdf") as doc:
            pages, length = [], 0
            for page in islice(doc, MAX_PDF_PAGES):
                pages.append(page.get_text("text"))
                length += len(pages[-1])
                if length > MAX_TEXT:
                    break
            return "\n".join(pages)
    except (RuntimeError, ValueError) as error:  # pymupdf reports a damaged file as a RuntimeError
        raise UnreadableResume('damaged or encrypted PDF') from error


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


def parse_resume_text(text: str) -> dict:
    normalized = re.sub(r"\s+", " ", (text or "")[:MAX_TEXT]).strip()

    detected_role = ""
    for role, pattern in ROLE_RULES:
        if re.search(pattern, normalized, flags=re.IGNORECASE):
            detected_role = role
            break

    return {
        "skills": resume_skills(normalized),
        "role": detected_role,
        "text_preview": normalized[:1200],
    }
