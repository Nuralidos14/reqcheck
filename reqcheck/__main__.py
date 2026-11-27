"""Точка входа: python -m reqcheck <документ> <отчёт>"""

import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="reqcheck",
        description="Проверка документа с требованиями и запись отчёта.",
    )
    parser.add_argument("input", help="путь к документу с требованиями (PDF, DOCX, MD, TXT)")
    parser.add_argument("output", help="путь к файлу отчёта (.md)")
    args = parser.parse_args()

    src = Path(args.input)
    if not src.exists():
        print(f"Ошибка: файл не найден: {src}", file=sys.stderr)
        return 1

    # TODO (шаги 1–4): чтение -> нарезка -> проверка требований -> проверка набора -> отчёт
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# Отчёт о проверке требований\n\nДокумент: {src.name}\n\n(каркас, проверка ещё не реализована)\n", encoding="utf-8")
    print(f"Отчёт записан: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
