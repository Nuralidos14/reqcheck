"""Точка входа: python -m reqcheck <документ> <отчёт>

Пример:
    python -m reqcheck docs/requirements.pdf reports/report.md
"""

import argparse
import sys
import time
from pathlib import Path

from .reader import full_text, read_document
from .splitter import split_requirements

ROOT = Path(__file__).resolve().parent.parent
CRITERIA_FILE = ROOT / "criteria.md"


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="reqcheck",
        description="ИИ-агент проверки требований: читает документ и записывает отчёт.",
    )
    parser.add_argument("input", help="путь к документу с требованиями (PDF, DOCX, MD, TXT)")
    parser.add_argument("output", help="путь к файлу отчёта (.md)")
    parser.add_argument("--batch-size", type=int, default=8, help="сколько требований отправлять в модель за один запрос")
    parser.add_argument("--split-only", action="store_true", help="только нарезать требования и показать их, без обращения к модели")
    parser.add_argument("--llm-split", action="store_true", help="всегда дополнительно нарезать требования с помощью модели")
    args = parser.parse_args()

    src = Path(args.input)
    if not src.exists():
        print(f"Ошибка: файл не найден: {src}", file=sys.stderr)
        return 1

    started = time.time()

    # 1. Чтение
    try:
        lines = read_document(src)
    except Exception as e:  # noqa: BLE001
        print(f"Ошибка чтения документа: {e}", file=sys.stderr)
        return 1
    document_text = full_text(lines)

    # 2. Нарезка правилами
    requirements = split_requirements(lines)
    with_ids = sum(1 for r in requirements if r.doc_id)
    print(f"Документ: {src.name}")
    print(f"Выделено требований правилами: {len(requirements)} (с идентификатором: {with_ids})")

    if args.split_only:
        for r in requirements:
            print(f"  {r.req_id} | {r.doc_id or '—':8} | {r.location} | {r.text[:80]}")
        return 0

    # подключение к модели (код Сергея)
    from .llm_client import GeminiClient
    from .reporter import generate_markdown_report
    from .validator import run_quality_audit

    try:
        client = GeminiClient()
    except RuntimeError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1

    # 2б. Запасная нарезка через LLM: если идентификаторов почти нет, правила могут пропустить требования
    if with_ids < 3 or args.llm_split:
        from .segmenter_llm import segment_with_llm

        print("Идентификаторов мало — дополнительно нарезаю требования с помощью модели…")
        llm_reqs = segment_with_llm(lines, client)
        print(f"Модель выделила требований: {len(llm_reqs)}")
        if len(llm_reqs) > len(requirements):
            requirements = llm_reqs

    if not requirements:
        print("Ошибка: в документе не найдено ни одного требования.", file=sys.stderr)
        return 1
    print(f"Итого требований для проверки: {len(requirements)}")

    # текст для проверки цитат: исходный документ + очищенные тексты требований
    quote_source = document_text + "\n" + "\n".join(r.text for r in requirements)

    criteria_text = CRITERIA_FILE.read_text(encoding="utf-8") if CRITERIA_FILE.exists() else ""

    # 3–4. Проверка требований и набора (код Сергея)
    print(f"Модель: {client.model}. Идёт проверка…")
    item_defects, set_analysis, dropped = run_quality_audit(
        requirements=requirements,
        full_document_text=quote_source,
        client=client,
        batch_size=args.batch_size,
        criteria_guide=criteria_text,
    )

    # вердикт считаем в коде: нельзя начинать разработку, если есть хотя бы одно критичное нарушение
    all_defects = item_defects + set_analysis.defects
    set_analysis.can_start_development = not any(d.severity == "критично" for d in all_defects)

    # 5. Отчёт
    generate_markdown_report(
        output_path=args.output,
        source_doc_path=src,
        model_name=client.model,
        requirements=requirements,
        item_defects=item_defects,
        set_analysis=set_analysis,
        dropped_hallucinations=dropped,
    )

    critical = sum(1 for d in all_defects if d.severity == "критично")
    print(f"Нарушений: {len(all_defects)} (критичных: {critical}), отброшено неподтверждённых: {dropped}")
    print(f"Время: {time.time() - started:.0f} с")
    print(f"Отчёт записан: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
