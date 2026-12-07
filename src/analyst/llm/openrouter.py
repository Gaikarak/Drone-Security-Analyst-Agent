"""Free-model OpenRouter client. Paid fallbacks are intentionally absent.

Free models are limited to roughly 20 requests/minute and 50 requests/day, so this client:
* answers from a disk cache first (key = models + prompt + image hash),
* keeps a persisted daily call counter (default budget 40),
* validates a response before it is cached, and
* makes at most two attempts per request (first try plus one retry on the next model).
"""

import base64
import hashlib
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

FREE_MODELS = [
    "nvidia/nemotron-3.5-super-vl:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
]

MAX_ATTEMPTS = 2


class OfflineError(RuntimeError):
    """No API key and nothing cached."""


class BudgetError(RuntimeError):
    """The daily free-tier budget is spent."""


class OpenRouterClient:
    def __init__(
        self,
        api_key: str | None,
        cache_dir: Path,
        budget: int = 40,
        transport: Callable[[dict], dict] | None = None,
        models: list[str] | None = None,
        today: Callable[[], str] | None = None,
    ) -> None:
        self.api_key = api_key or ""
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.budget = budget
        self.transport = transport or (lambda payload: _http_transport(payload, self.api_key))
        self.models = list(models or FREE_MODELS)
        if any(not model.endswith(":free") for model in self.models):
            raise ValueError("Only :free OpenRouter models are allowed")
        self._today = today or (lambda: date.today().isoformat())
        self._budget_file = self.cache_dir / "budget.json"
        self.http_calls = 0

    @property
    def used(self) -> int:
        """Calls made today, persisted so a restart cannot reset the counter."""
        try:
            doc = json.loads(self._budget_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        return int(doc.get("used", 0)) if doc.get("date") == self._today() else 0

    def _spend(self) -> None:
        self._budget_file.write_text(
            json.dumps({"date": self._today(), "used": self.used + 1}), encoding="utf-8"
        )
        self.http_calls += 1

    def cache_path(self, prompt: str, image_bytes: bytes | None) -> Path:
        return self.cache_dir / f"{_cache_key(self.models, prompt, image_bytes)}.json"

    def is_cached(self, prompt: str, image_bytes: bytes | None = None) -> bool:
        return self.cache_path(prompt, image_bytes).exists()

    def complete_json(
        self,
        prompt: str,
        schema: dict[str, Any],
        image_bytes: bytes | None = None,
        validator: Callable[[dict], Any] | None = None,
    ) -> dict:
        cached = self.cache_path(prompt, image_bytes)
        if cached.exists():
            return json.loads(cached.read_text(encoding="utf-8"))
        if not self.api_key:
            raise OfflineError("OPENROUTER_API_KEY is not set")
        last_error: Exception | None = None
        for model in self.models[:MAX_ATTEMPTS]:
            if self.used >= self.budget:
                raise BudgetError(f"Daily OpenRouter budget of {self.budget} calls is spent")
            self._spend()
            try:
                parsed = _parse_content(self.transport(_payload(model, prompt, schema, image_bytes)))
                if validator is not None:
                    validator(parsed)
            except (ValueError, KeyError, IndexError, TypeError, OSError, URLError) as exc:
                # ValueError covers JSON errors and pydantic.ValidationError.
                last_error = exc
                continue
            cached.write_text(json.dumps(parsed), encoding="utf-8")
            return parsed
        raise RuntimeError(f"OpenRouter free models failed: {last_error}")


def _cache_key(models: list[str], prompt: str, image_bytes: bytes | None) -> str:
    digest = hashlib.sha256()
    digest.update("|".join(models).encode())
    digest.update(b"\0")
    digest.update(prompt.encode())
    digest.update(b"\0")
    digest.update(hashlib.sha256(image_bytes or b"").digest())
    return digest.hexdigest()


def _payload(model: str, prompt: str, schema: dict[str, Any], image_bytes: bytes | None) -> dict:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    if image_bytes is not None:
        encoded = base64.b64encode(image_bytes).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
    return {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "observation", "strict": True, "schema": schema},
        },
        "provider": {"require_parameters": True},
    }


def _parse_content(raw: dict) -> dict:
    content = raw["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    start = content.find("{")
    end = content.rfind("}")
    if start < 0 or end < start:
        raise ValueError("model did not return JSON")
    parsed = json.loads(content[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("model JSON is not an object")
    return parsed


def _http_transport(payload: dict, key: str) -> dict:
    request = Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https URL
        return json.loads(response.read().decode())
