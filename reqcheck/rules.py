import re
from .models import Defect, Requirement

# (regex, код_критерия, severity, пояснение, рекомендация)
VAGUE_PATTERNS: list[tuple[str, str, str, str, str]] = [
    (
        r"\bбыстр\w*\b|\bмгновенн\w*\b|\bв реальном времени\b|\bсвоевременн\w*\b",
        "C-VER",
        "критично",
        "Не заданы измеримые временные рамки или метрики отклика/своевременности.",
        "Указать точный порог (например, время отклика, SLA или допустимую задержку в секундах/мс).",
    ),
    (
        r"\bудобн\w*\b|\bинтуитивн\w*\b|\bдружелюбн\w*\b|\bкомфортн\w*\b",
        "C-VER",
        "критично",
        "Субъективная оценка удобства/интерфейса без проверяемых критериев приёмки.",
        "Заменить на проверяемые критерии (сценарии, время выполнения задачи, требования к доступности).",
    ),
    (
        r"\bпри необходимости\b|\bпо возможности\b|\bкак правило\b|\bжелательно\b|\bдостаточн\w*\b",
        "C-UNAMB",
        "критично",
        "Неоднозначное или условное слово без чёткого критерия/порога.",
        "Задать точное условие выполнения или количественный порог вместо «достаточно» / «при необходимости».",
    ),
    (
        r"\bи т\.?\s?д\.?|\bи т\.?\s?п\.?|\bи др\.?|\bи прочее\b",
        "C-COMP",
        "критично",
        "Открытый перечень («и т.д.», «и прочее») делает требование неполным и непроверяемым.",
        "Указать закрытый перечень допустимых вариантов или описать правило отбора.",
    ),
    (
        r"\bэффективн\w*\b|\bоптимальн\w*\b|\bнад[её]жн\w*\b|\bмасштабируем\w*\b|\bсовременн\w*\b|\bрелевантн\w*\b",
        "C-UNAMB",
        "критично",
        "Общая оценочная формулировка без чёткого определения и критерия проверки.",
        "Конкретизировать: указать стандарты, метрики, объёмы или правила релевантности.",
    ),
]


def check_rules(req: Requirement) -> list[Defect]:
    defects: list[Defect] = []
    text = req.text

    for pattern, criterion_code, severity, explanation, fix in VAGUE_PATTERNS:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            quote = match.group(0)
            defects.append(
                Defect(
                    req_id=req.req_id,
                    criterion=criterion_code,
                    severity=severity,  # type: ignore[arg-type]
                    quote=quote,
                    location=req.location,
                    explanation=f"Найдена формулировка «{quote}». {explanation}",
                    fix=fix,
                )
            )

    and_or_matches = list(re.finditer(r"\bи/или\b", text, flags=re.IGNORECASE))
    if len(and_or_matches) >= 2:
        defects.append(
            Defect(
                req_id=req.req_id,
                criterion="C-UNAMB",
                severity="критично",
                quote=text[:180].strip(),
                location=req.location,
                explanation="Конструкция «и/или» используется несколько раз, что создаёт двусмысленность логики.",
                fix="Разбить требование на отдельные чёткие пункты или явно описать допустимые комбинации.",
            )
        )

    return defects