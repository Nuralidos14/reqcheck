"""Чтение документа с требованиями: PDF, DOCX, MD, TXT.

Результат — список строк с привязкой к месту в документе (страница, номер строки или абзаца),
чтобы каждое нарушение в отчёте ссылалось на конкретное место.
"""

from dataclasses import dataclass
from pathlib import Path

SUPPORTED = {".pdf", ".docx", ".md", ".markdown", ".txt"}


@dataclass
class Line:
    text: str
    page: int | None  # номер страницы (только для PDF)
    num: int          # номер строки (PDF, MD, TXT) или абзаца (DOCX)
    kind: str         # "line" или "para" — для подписи места в отчёте

    def where(self) -> str:
        unit = "абз." if self.kind == "para" else "строка"
        if self.page is not None:
            return f"стр. {self.page}, {unit} {self.num}"
        return f"{unit} {self.num}"


def read_document(path: str | Path) -> list[Line]:
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(
            f"Формат {ext or '(без расширения)'} не поддерживается. Поддерживаются: PDF, DOCX, MD, TXT."
        )
    if ext == ".pdf":
        return _read_pdf(p)
    if ext == ".docx":
        return _read_docx(p)
    return _read_text(p)


def _read_pdf(p: Path) -> list[Line]:
    import pdfplumber

    lines: list[Line] = []
    with pdfplumber.open(p) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            for i, raw in enumerate(text.splitlines(), start=1):
                lines.append(Line(raw.rstrip(), page_no, i, "line"))
            # пустая строка между страницами, чтобы не склеивать абзацы через разрыв страницы
            lines.append(Line("", page_no, 0, "line"))
    if not any(l.text.strip() for l in lines):
        raise ValueError(
            "Из PDF не удалось извлечь текст. Возможно, это скан (картинка). Нужен PDF с текстовым слоем."
        )
    return lines


def _read_docx(p: Path) -> list[Line]:
    import docx

    d = docx.Document(str(p))
    lines: list[Line] = []
    n = 0
    for para in d.paragraphs:
        n += 1
        style = (para.style.name or "").lower() if para.style is not None else ""
        text = para.text.strip()
        if text and style.startswith(("heading", "заголовок", "title")):
            text = "# " + text  # помечаем заголовок, как в Markdown
        lines.append(Line(text, None, n, "para"))
        lines.append(Line("", None, n, "para"))  # абзацы DOCX всегда разделены
    # таблицы: каждая строка таблицы — отдельный абзац
    for table in d.tables:
        for row in table.rows:
            n += 1
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            # убираем повторы объединённых ячеек
            uniq = list(dict.fromkeys(cells))
            lines.append(Line(" | ".join(uniq), None, n, "para"))
            lines.append(Line("", None, n, "para"))
    return lines


def _read_text(p: Path) -> list[Line]:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp1251"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    return [Line(t.rstrip(), None, i, "line") for i, t in enumerate(text.splitlines(), start=1)]


def full_text(lines: list[Line]) -> str:
    return "\n".join(l.text for l in lines)
