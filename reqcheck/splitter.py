"""Нарезка документа на отдельные требования.

Как работает:
1. Требование с идентификатором: строка начинается с ID вида FR-01, NFR-3, REQ12, ТР-5
   или с многоуровневого номера 3.2.1 (если дальше есть «должен», «может» и т.п.).
   Перенесённые строки (PDF) приклеиваются к требованию.
2. Требование без идентификатора: предложение вне пронумерованных требований,
   в котором есть модальное слово («должен», «обязан», «может», «необходимо» …).
   Агент присваивает ему свой ID и сохраняет цитату.
3. Каждое требование получает ID в отчёте R-01, R-02 … и место: раздел + страница/строка.
"""

import re

from .models import Requirement
from .reader import Line

# ID требования: заглавные буквы (лат. или рус.) + необязательный дефис + цифры: FR-01, NFR-3, REQ12, ТР-5, UC-2.1
LETTER_ID = r"[A-ZА-ЯЁ]{1,8}[-_]?\d+(?:[.\-]\d+)*"
# многоуровневый номер пункта: 3.2.1, 4.1
NUMERIC_ID = r"\d+(?:\.\d+)+"

ID_LINE_RE = re.compile(
    r"^\s*(?:[-*•–]\s*)?(?:\*\*|__)?"
    rf"(?P<id>{LETTER_ID}|{NUMERIC_ID})"
    r"\.?(?:\*\*|__)?[.):\]]?(?:\*\*|__)?(?:\s+|$)(?P<rest>.*)$"
)

MODAL_RE = re.compile(
    r"(?<![а-яё])(долж(?:ен|на|но|ны)|обязан\w*|необходимо|можно|нельзя|требуется|следует|может|могут|"
    r"позволя\w*|обеспечива\w*|предусм\w*|поддержива\w*)(?![а-яё])",
    re.IGNORECASE,
)

MD_HEADING_RE = re.compile(r"^\s*#{1,6}\s+(?P<title>.+)$")
NUM_HEADING_RE = re.compile(r"^\s*(?P<title>\d+(?:\.\d+)*\.?\s+[A-ZА-ЯЁ].{0,80})$")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZА-ЯЁ«\"])")
TERMINATORS = (".", "!", "?", ":", ";")


def _clean(text: str) -> str:
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"\s+", " ", text)
    return text.strip().strip("|").strip()


def _heading_title(text: str) -> str | None:
    m = MD_HEADING_RE.match(text)
    if m:
        return _clean(m.group("title"))
    m = NUM_HEADING_RE.match(text)
    if m:
        title = _clean(m.group("title"))
        # заголовок: короткий, без точки в конце и без модальных слов
        if len(title.split()) <= 10 and not title.endswith(".") and not MODAL_RE.search(title):
            return title
    return None


class _Block:
    def __init__(self, doc_id: str, first: Line, section: str, text: str):
        self.doc_id = doc_id  # "" — блок без идентификатора
        self.first = first
        self.section = section
        self.parts = [text] if text else []
        self.last_text = text

    def add(self, text: str) -> None:
        self.parts.append(text)
        self.last_text = text

    @property
    def text(self) -> str:
        return _clean(" ".join(self.parts))


def split_requirements(lines: list[Line]) -> list[Requirement]:
    blocks: list[_Block] = []
    section = ""
    current: _Block | None = None

    for line in lines:
        raw = line.text
        if not raw.strip():
            current = None
            continue

        title = _heading_title(raw)
        m = ID_LINE_RE.match(raw)

        # заголовок без номера (часто в PDF): короткая строка с заглавной буквы, без точки в конце,
        # без модальных слов, и предыдущая мысль закончена
        if not title and not m:
            s = raw.strip()
            prev_done = current is None or current.last_text.rstrip().rstrip("*_").endswith(TERMINATORS)
            if (
                prev_done
                and len(s.split()) <= 6
                and len(s) <= 60
                and s[:1].isupper()
                and not s.endswith(TERMINATORS + (",",))
                and not MODAL_RE.search(s)
                and "|" not in s
            ):
                title = _clean(s)

        # многоуровневый номер без модального слова — это заголовок пункта, а не требование
        if m and re.fullmatch(NUMERIC_ID, m.group("id")) and not MODAL_RE.search(m.group("rest")):
            m = None
            title = title or _clean(raw)

        if title and not m:
            section = title
            current = None
            continue

        if m:
            current = _Block(m.group("id"), line, section, m.group("rest"))
            blocks.append(current)
            continue

        stripped = raw.strip()
        if current is not None:
            prev = current.last_text.rstrip().rstrip("*_").rstrip()
            continues = (not prev) or (not prev.endswith(TERMINATORS)) or stripped[:1].islower()
            if continues:
                current.add(stripped)
                continue

        # новый блок свободного текста
        current = _Block("", line, section, stripped)
        blocks.append(current)

    requirements: list[Requirement] = []

    def add_req(doc_id: str, text: str, block: _Block) -> None:
        loc = block.first.where()
        if block.section:
            loc = f"разд. «{block.section}», {loc}"
        requirements.append(
            Requirement(
                req_id=f"R-{len(requirements) + 1:02d}",
                doc_id=doc_id,
                text=text,
                location=loc,
            )
        )

    for b in blocks:
        if b.doc_id:
            if b.text:
                add_req(b.doc_id, b.text, b)
            continue
        # блок без ID: берём только предложения-требования
        for sentence in SENTENCE_SPLIT_RE.split(b.text):
            sentence = sentence.strip()
            if len(sentence) >= 15 and MODAL_RE.search(sentence) and not sentence.startswith(("#", ">")):
                add_req("", sentence, b)

    return requirements
