import hashlib
import json
import os
import time
from pathlib import Path
from typing import Type, TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel

from .models import (
    BatchDefectResponse,
    Requirement,
    SetAnalysisResponse,
)
from .prompts import ITEM_SYSTEM_PROMPT, SET_SYSTEM_PROMPT

load_dotenv()

T = TypeVar("T", bound=BaseModel)


class GeminiClient:
    def __init__(
        self,
        model: str | None = None,
        cache_dir: str = ".reqcheck_cache",
        max_retries: int = 5,
    ):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "Не найден GEMINI_API_KEY. Добавьте его в файл .env (см. .env.example)."
            )
        self.client = genai.Client(api_key=api_key)
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_retries = max_retries

    def _cache_path(self, prompt: str, schema_name: str) -> Path:
        raw = f"{self.model}::{schema_name}::{prompt}".encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _generate_json(self, system_instruction: str, prompt: str, schema: Type[T]) -> T:
        cache_file = self._cache_path(f"{system_instruction}\n{prompt}", schema.__name__)
        if cache_file.exists():
            cached_data = json.loads(cache_file.read_text(encoding="utf-8"))
            return schema.model_validate(cached_data)

        delay = 4.0
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=0.0,
                        response_mime_type="application/json",
                        response_schema=schema,
                    ),
                )
                if not response.text:
                    raise ValueError("Пустой ответ от модели Gemini.")

                parsed = schema.model_validate_json(response.text)
                cache_file.write_text(
                    parsed.model_dump_json(ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                return parsed

            except APIError as e:
                last_error = e
                code = getattr(e, "code", None)
                if code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    time.sleep(delay)
                    delay = min(delay * 2, 60.0)
                    continue
                raise
            except Exception as e:
                last_error = e
                if attempt < self.max_retries:
                    time.sleep(2.0)
                    continue
                raise

        raise RuntimeError(f"Не удалось получить ответ от Gemini: {last_error}")

    def analyze_requirements_batch(
        self,
        batch: list[Requirement],
        criteria_guide: str = "",
    ) -> list:
        system_prompt = ITEM_SYSTEM_PROMPT
        if criteria_guide:
            system_prompt = f"{system_prompt}\n\n{criteria_guide}"

        payload = [
            {
                "req_id": r.req_id,
                "doc_id": r.doc_id,
                "location": r.location,
                "text": r.text,
            }
            for r in batch
        ]
        user_prompt = (
            "Проанализируй следующие требования и верни список найденных нарушений:\n"
            + json.dumps(payload, ensure_ascii=False, indent=2)
        )

        result = self._generate_json(system_prompt, user_prompt, BatchDefectResponse)
        return result.defects

    def analyze_whole_set(
        self,
        requirements: list[Requirement],
        found_defects_count: int,
        criteria_guide: str = "",
    ) -> SetAnalysisResponse:
        system_prompt = SET_SYSTEM_PROMPT
        if criteria_guide:
            system_prompt = f"{system_prompt}\n\n{criteria_guide}"

        compact_reqs = [
            {"req_id": r.req_id, "location": r.location, "text": r.text}
            for r in requirements
        ]
        user_prompt = (
            f"Всего требований: {len(requirements)}. На этапе проверки каждого требования найдено дефектов: {found_defects_count}.\n"
            "Полный список требований:\n"
            + json.dumps(compact_reqs, ensure_ascii=False, indent=2)
        )

        return self._generate_json(system_prompt, user_prompt, SetAnalysisResponse)