"""Нарезка требований с помощью LLM — запасной вариант.

Используется, когда в документе почти нет идентификаторов (FR-01, 3.2.1 …),
и правила из splitter.py могут пропустить требования, написанные без слов «должен», «может»
(например: «После трёх неудачных попыток вход блокируется на 15 минут»).

Анти-галлюцинация: модель обязана вернуть ДОСЛОВНЫЙ текст требования.
Каждое требование ищется в исходном документе; ненайденные отбрасываются.
"""

import json
import re

from pydantic import BaseModel, Field

from .models import Requirement
from .reader import Line

SEGMENT_SYSTEM_PROMPT = """\
Ты — эксперт по инженерии требований. Тебе дают текст документа с требованиями к системе.
Выдели из него все отдельные требования.

Требование — утверждение о том, что система, пользователь или роль должны делать,
или каким свойством система должна обладать. Оно может быть написано без слова «должен»
(например: «Неполученная бронь снимается через 24 часа»).

НЕ считай требованиями: заголовки, введение и описание назначения документа, определения терминов,
номера версий, пустые фразы.

ПРАВИЛА:
1. Поле text — ДОСЛОВНЫЙ текст требования из документа, без изменений и сокращений.
2. Если в одном предложении требование и у него есть номер в документе (FR-01, 3.2.1, UC-2) —
   укажи номер в doc_id, иначе оставь doc_id пустым.
3. Сохраняй порядок требований, как в документе.
"""

CHUNK_CHARS = 20000


class _Item(BaseModel):
    doc_id: str = ""
    text: str


class SegmentResponse(BaseModel):
    requirements: list[_Item] = Field(default_factory=list)


def _norm(s: str) -> str:
    s = s.replace("**", "").replace("__", "")
    return re.sub(r"\s+", " ", s).strip().lower()


def _chunks(lines: list[Line]) -> list[list[Line]]:
    chunks: list[list[Line]] = [[]]
    size = 0
    for line in lines:
        if size + len(line.text) > CHUNK_CHARS and chunks[-1]:
            chunks.append([])
            size = 0
        chunks[-1].append(line)
        size += len(line.text) + 1
    return chunks


def _locate(text: str, lines: list[Line]) -> Line | None:
    """Находит строку документа, с которой начинается требование."""
    head = _norm(text)[:40]
    joined = ""
    starts: list[tuple[int, Line]] = []
    for line in lines:
        starts.append((len(joined), line))
        joined += _norm(line.text) + " "
    pos = joined.find(head)
    if pos < 0:
        return None
    found = starts[0][1]
    for offset, line in starts:
        if offset > pos:
            break
        found = line
    return found


def segment_with_llm(lines: list[Line], client) -> list[Requirement]:
    doc_norm = " ".join(_norm(l.text) for l in lines)
    result: list[Requirement] = []

    for chunk in _chunks(lines):
        text = "\n".join(l.text for l in chunk if l.text.strip())
        if not text.strip():
            continue
        prompt = "Текст документа:\n" + json.dumps(text, ensure_ascii=False)
        resp = client._generate_json(SEGMENT_SYSTEM_PROMPT, prompt, SegmentResponse)
        for item in resp.requirements:
            t = re.sub(r"\s+", " ", item.text.replace("**", "")).strip()
            if len(t) < 10 or _norm(t) not in doc_norm:
                continue  # модель изменила текст или выдумала — отбрасываем
            line = _locate(t, chunk) or _locate(t, lines)
            loc = line.where() if line else "место не определено"
            result.append(
                Requirement(
                    req_id=f"R-{len(result) + 1:02d}",
                    doc_id=item.doc_id.strip(),
                    text=t,
                    location=loc,
                )
            )
    return result
