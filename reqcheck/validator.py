import re
from .llm_client import GeminiClient
from .models import Defect, Requirement, SetAnalysisResponse
from .rules import check_rules


def _normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def is_quote_valid(quote: str, full_document_text: str, req_text: str = "") -> bool:
    """Проверяет, что цитата реально присутствует в требовании или исходном документе."""
    q_norm = _normalize_spaces(quote)
    if len(q_norm) < 2:
        return False

    if req_text and q_norm in _normalize_spaces(req_text):
        return True
    if q_norm in _normalize_spaces(full_document_text):
        return True
    return False


def run_quality_audit(
    requirements: list[Requirement],
    full_document_text: str,
    client: GeminiClient,
    batch_size: int = 8,
    criteria_guide: str = "",
) -> tuple[list[Defect], SetAnalysisResponse, int]:
    """
    Возвращает:
    - unique_defects: проверенные дефекты по отдельным требованиям
    - set_analysis: результаты проверки набора целиком
    - dropped_hallucinations: сколько дефектов отброшено из-за несуществующих цитат
    """
    req_map = {r.req_id: r for r in requirements}
    # Словарь по ключу (req_id, criterion): при совпадении оставляем вариант от LLM
    dedup_by_key: dict[tuple[str, str], Defect] = {}
    dropped_hallucinations = 0

    # Слой 1: Детерминированные правила без LLM
    for req in requirements:
        for rule_defect in check_rules(req):
            key = (rule_defect.req_id, rule_defect.criterion)
            dedup_by_key[key] = rule_defect

    # Слой 2: Пакетная проверка через Gemini (перезаписывает правила при совпадении (req_id, criterion))
    for i in range(0, len(requirements), batch_size):
        batch = requirements[i : i + batch_size]
        llm_defects = client.analyze_requirements_batch(batch, criteria_guide=criteria_guide)

        for d in llm_defects:
            target_req = req_map.get(d.req_id)
            req_text = target_req.text if target_req else ""
            if is_quote_valid(d.quote, full_document_text, req_text):
                if target_req and not d.location:
                    d.location = target_req.location
                key = (d.req_id, d.criterion)
                dedup_by_key[key] = d
            else:
                dropped_hallucinations += 1

    unique_defects = list(dedup_by_key.values())

    # Шаг 4 конвейера: Проверка набора целиком
    set_analysis = client.analyze_whole_set(
        requirements,
        len(unique_defects),
        criteria_guide=criteria_guide,
    )

    valid_set_defects: list[Defect] = []
    seen_set_keys: set[tuple[str, str, str]] = set()
    for d in set_analysis.defects:
        if is_quote_valid(d.quote, full_document_text):
            # в ключ входит цитата: у "SET" может быть несколько разных пропусков S-COMP
            key = (d.req_id, d.criterion, _normalize_spaces(d.quote))
            if key not in seen_set_keys:
                seen_set_keys.add(key)
                valid_set_defects.append(d)
        else:
            dropped_hallucinations += 1
    set_analysis.defects = valid_set_defects

    return unique_defects, set_analysis, dropped_hallucinations