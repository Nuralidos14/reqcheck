from typing import Literal
from pydantic import BaseModel, Field


SeverityType = Literal["критично", "замечание"]


class Requirement(BaseModel):
    req_id: str          # Например: "R-01"
    doc_id: str = ""     # ИД из документа, например: "FR-01" или "3.2.1"
    text: str            # Полный текст требования
    location: str        # Например: "стр. 3, п. 2.4"


class Defect(BaseModel):
    req_id: str          # "R-07" или "SET" (для ошибок по набору целиком)
    criterion: str       # Код из criteria.md: "C-UNAMB", "C-VER", "S-CONS" и т.д.
    severity: SeverityType
    quote: str           # Точная цитата из документа
    location: str        # "стр. 3, п. 2.4"
    explanation: str     # Понятное объяснение на русском, в чём проблема
    fix: str             # Конкретное предложение, как переписать


class BatchDefectResponse(BaseModel):
    defects: list[Defect] = Field(default_factory=list)


class SetAnalysisResponse(BaseModel):
    defects: list[Defect] = Field(default_factory=list)
    missing_areas: list[str] = Field(default_factory=list)
    can_start_development: bool
    executive_summary: str
    top_5_fixes: list[str] = Field(default_factory=list)