from collections import Counter
from datetime import datetime
from pathlib import Path
import subprocess

from .models import Defect, Requirement, SetAnalysisResponse


def get_git_commit_short() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:
        return "unknown"


def _escape_md_cell(text: str) -> str:
    return text.replace("\n", " ").replace("|", "\\|").strip()


def generate_markdown_report(
    output_path: str | Path,
    source_doc_path: str | Path,
    model_name: str,
    requirements: list[Requirement],
    item_defects: list[Defect],
    set_analysis: SetAnalysisResponse,
    dropped_hallucinations: int = 0,
) -> None:
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    commit_hash = get_git_commit_short()
    all_defects = item_defects + set_analysis.defects

    can_start_development = not any(d.severity == "критично" for d in all_defects)
    critical_defects = [d for d in all_defects if d.severity == "критично"]
    severity_counts = Counter(d.severity for d in all_defects)
    criterion_counts = Counter(d.criterion for d in all_defects)

    defects_by_req: dict[str, list[Defect]] = {}
    for d in item_defects:
        defects_by_req.setdefault(d.req_id, []).append(d)

    lines: list[str] = []

    # 1. Паспорт прогона
    lines.append("# Отчёт автоматического аудита требований\n")
    lines.append("## 1. Паспорт прогона\n")
    lines.append("| Параметр | Значение |")
    lines.append("| :--- | :--- |")
    lines.append(f"| **Анализируемый документ** | `{Path(source_doc_path).as_posix()}` |")
    lines.append(f"| **Дата и время прогона** | {now_str} |")
    lines.append(f"| **Модель LLM** | `{model_name}` (temperature = 0) |")
    lines.append(f"| **Версия кода (Git commit)** | `{commit_hash}` |")
    lines.append(f"| **Стандарты проверки** | ISO/IEC/IEEE 29148:2018 (п. 5.2.5, 5.2.6), IEEE 830-1998 (п. 4.3) |")
    lines.append(f"| **Всего выделено требований** | {len(requirements)} |")
    lines.append(f"| **Всего подтверждённых дефектов** | {len(all_defects)} |")
    lines.append(f"| **Отброшено неподтверждённых цитат** | {dropped_hallucinations} |\n")

    # 2. Таблица нарезки требований
    lines.append("## 2. Таблица нарезки требований\n")
    lines.append("| ИД в отчёте | ИД в документе | Локация | Формулировка требования |")
    lines.append("| :--- | :--- | :--- | :--- |")
    for r in requirements:
        doc_id = _escape_md_cell(r.doc_id) if r.doc_id else "—"
        loc = _escape_md_cell(r.location)
        txt = _escape_md_cell(r.text)
        lines.append(f"| **{r.req_id}** | {doc_id} | {loc} | {txt} |")
    lines.append("")

    # 3. Проверка каждого требования
    lines.append("## 3. Проверка каждого требования\n")
    if not requirements:
        lines.append("Требования в документе не выделены.\n")
    else:
        for r in requirements:
            r_defects = defects_by_req.get(r.req_id, [])
            lines.append(f"### {r.req_id} ({r.location})\n")
            lines.append(f"> {r.text}\n")
            if not r_defects:
                lines.append("Нарушений нет.\n")
            else:
                for idx, d in enumerate(r_defects, start=1):
                    lines.append(f"{idx}. **[{d.severity.upper()}] `{d.criterion}`**")
                    lines.append(f"   - **Цитата:** «{d.quote}»")
                    lines.append(f"   - **Место:** {d.location}")
                    lines.append(f"   - **Проблема:** {d.explanation}")
                    lines.append(f"   - **Как исправить:** {d.fix}")
                lines.append("")

    # 4. Проверка набора требований целиком
    lines.append("## 4. Проверка набора требований целиком (противоречия, дубли, пропуски)\n")
    if set_analysis.defects:
        lines.append("### Выявленные дефекты набора\n")
        for idx, d in enumerate(set_analysis.defects, start=1):
            lines.append(f"{idx}. **[{d.severity.upper()}] `{d.criterion}`** (`{d.req_id}`)")
            lines.append(f"   - **Цитата:** «{d.quote}»")
            lines.append(f"   - **Место:** {d.location}")
            lines.append(f"   - **Проблема:** {d.explanation}")
            lines.append(f"   - **Как исправить:** {d.fix}")
        lines.append("")
    else:
        lines.append("Прямых противоречий или дублей между требованиями не выявлено.\n")

    if set_analysis.missing_areas:
        lines.append("### Потенциальные пропуски в документе\n")
        for area in set_analysis.missing_areas:
            lines.append(f"- {area}")
        lines.append("")

    # 5. Сводка и итог
    lines.append("## 5. Сводка и итог\n")
    lines.append("### Статистика по критичности\n")
    lines.append("| Уровень серьёзности | Количество |")
    lines.append("| :--- | :---: |")
    lines.append(f"| критично | {severity_counts.get('критично', 0)} |")
    lines.append(f"| замечание | {severity_counts.get('замечание', 0)} |\n")

    lines.append("### Список критичных дефектов\n")
    if critical_defects:
        for idx, d in enumerate(critical_defects, start=1):
            lines.append(
                f"{idx}. **`{d.req_id}`** (`{d.criterion}`, {d.location}): "
                f"«{d.quote}» — {d.explanation}"
            )
        lines.append("")
    else:
        lines.append("Критических дефектов не обнаружено.\n")

    if criterion_counts:
        lines.append("### Распределение по кодам критериев\n")
        lines.append("| Код критерия | Количество |")
        lines.append("| :--- | :---: |")
        for crit, count in criterion_counts.most_common():
            lines.append(f"| `{_escape_md_cell(crit)}` | {count} |")
        lines.append("")

    verdict_badge = (
        "**МОЖНО НАЧИНАТЬ РАЗРАБОТКУ** (критических дефектов не обнаружено)"
        if can_start_development
        else "**НЕЛЬЗЯ НАЧИНАТЬ РАЗРАБОТКУ БЕЗ ДОРАБОТКИ ТЗ**"
    )
    lines.append("### Итоговый вердикт\n")
    lines.append(f"**Решение:** {verdict_badge}\n")
    lines.append(f"{set_analysis.executive_summary}\n")

    if set_analysis.top_5_fixes:
        lines.append("### Топ-5 приоритетных исправлений\n")
        for i, fix_item in enumerate(set_analysis.top_5_fixes[:5], start=1):
            lines.append(f"{i}. {fix_item}")
        lines.append("")

    out_file.write_text("\n".join(lines), encoding="utf-8")