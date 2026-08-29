"""Two provider adapters behind one signature. Transport only.

EVAL.md 12.2 is frozen and pins every generation parameter set here. This module
knows about HTTP envelopes and nothing about the six fields: `parse_response`
surfaces the model's raw text, and deciding whether that text is a valid
extraction is `src/extract.py`'s job. Keeping the boundary there stops the
adapters coupling to the payload schema, which is what would make a provider
change look like a scoring change.

The two APIs are not the same shape and no attempt is made to pretend otherwise.
Google takes the key in an `x-goog-api-key` header and nests usage under
`usageMetadata`; DeepSeek is OpenAI-shaped with `Authorization: Bearer` and a
flat `usage` object. `build_request` returns the key in `headers` and never in
`url` or `body`, so the persisted `request_body` is key-free by construction
rather than by a redaction step that could be forgotten (EVAL.md 12, sec 6).

Note for whoever writes CLOSED_BOOK.md: a truncated response sets
`finish_reason` to MAX_TOKENS/length *and* will cause `extract.py` to record a
parse_error, because truncated JSON is malformed JSON. Those are two facts about
one event. Do not add the two rates together.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Final, Protocol  # JSON is arbitrary; typed at the parse boundary

# EVAL.md 12.2, frozen 2026-08-28. Do not vary these per provider or per issuer.
TEMPERATURE: Final[float] = 0.0
MAX_OUTPUT_TOKENS: Final[int] = 512
TIMEOUT_S: Final[int] = 95  # 3x measured p99 of 31,381 ms over 13 calls, 2026-08-28

GEMINI_URL: Final[str] = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
DEEPSEEK_URL: Final[str] = "https://api.deepseek.com/chat/completions"

CONTENT_TYPE: Final[str] = "application/json; charset=utf-8"

# Transport-level retries. 4xx other than 429 are configuration faults: retrying
# them burns the run and fills response_cache with identical failures.
RETRY_STATUSES: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS: Final[int] = 4
BACKOFF_BASE_S: Final[float] = 2.0


@dataclass(frozen=True)
class ProviderResponse:
    """Parsed envelope. `text` is None when the provider returned no content."""

    text: str | None
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    finish_reason: str | None
    served_identity: str | None


@dataclass(frozen=True)
class Attempt:
    """One HTTP attempt. Every attempt becomes a `response_cache` row (sec 7 test 8)."""

    request_body: str
    raw_response: str
    http_status: int | None
    latency_ms: int
    error: str | None


class Adapter(Protocol):
    name: str

    def build_request(
        self, model: str, prompt: str, api_key: str
    ) -> tuple[str, dict[str, str], str]: ...

    def parse_response(self, raw: str) -> ProviderResponse: ...


def _dumps(payload: dict[str, Any]) -> str:
    """ensure_ascii=False per EVAL.md 12.2: Huhtamaki and Metsa Board must reach
    both providers as the same bytes, or sec 7 test 4 asserts over escapes."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _int(value: Any) -> int:
    """Absent or null token counts are zero. Both providers omit a count rather
    than sending 0: DeepSeek drops `completion_tokens_details` entirely with
    thinking disabled, and Gemini omits `thoughtsTokenCount`. Verified against
    the 2026-08-28 fixtures."""
    return 0 if value is None else int(value)


class GeminiAdapter:
    name = "gemini"

    def build_request(
        self, model: str, prompt: str, api_key: str
    ) -> tuple[str, dict[str, str], str]:
        # Header auth, never `?key=`. urllib.error.HTTPError carries `.url`, and a
        # key in the query string reaches any log line that formats it.
        headers = {"x-goog-api-key": api_key, "Content-Type": CONTENT_TYPE}
        body = _dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": TEMPERATURE,
                    "candidateCount": 1,
                    "responseMimeType": "application/json",
                    "maxOutputTokens": MAX_OUTPUT_TOKENS,
                    # EVAL.md 12.2 as amended 2026-08-29. "low" is the floor for
                    # gemini-3.7-flash: "minimal" errors, and thinking cannot be
                    # fully disabled on Gemini 3 Flash. DeepSeek can disable
                    # outright; the asymmetry is disclosed, not engineered away.
                    "thinkingConfig": {"thinkingLevel": "low"},
                },
            }
        )
        return GEMINI_URL.format(model=model), headers, body

    def parse_response(self, raw: str) -> ProviderResponse:
        doc: Any = json.loads(raw)
        usage: Any = doc.get("usageMetadata") or {}
        candidates: Any = doc.get("candidates") or []
        if not candidates:
            # Prompt-level block: promptFeedback is set and no candidate exists.
            return ProviderResponse(
                text=None,
                prompt_tokens=_int(usage.get("promptTokenCount")),
                completion_tokens=_int(usage.get("candidatesTokenCount")),
                reasoning_tokens=_int(usage.get("thoughtsTokenCount")),
                finish_reason=(doc.get("promptFeedback") or {}).get("blockReason"),
                served_identity=doc.get("modelVersion"),
            )
        candidate: Any = candidates[0]
        parts: Any = (candidate.get("content") or {}).get("parts") or []
        # Skip thought parts. thinkingBudget=0 should mean there are none; if one
        # appears, the pin failed and reasoning_tokens will say so.
        chunks = [
            str(p["text"]) for p in parts if not p.get("thought") and "text" in p
        ]
        return ProviderResponse(
            text="".join(chunks) if chunks else None,
            prompt_tokens=_int(usage.get("promptTokenCount")),
            completion_tokens=_int(usage.get("candidatesTokenCount")),
            reasoning_tokens=_int(usage.get("thoughtsTokenCount")),
            finish_reason=candidate.get("finishReason"),
            served_identity=doc.get("modelVersion"),
        )


class DeepSeekAdapter:
    name = "deepseek"

    def build_request(
        self, model: str, prompt: str, api_key: str
    ) -> tuple[str, dict[str, str], str]:
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": CONTENT_TYPE}
        body = _dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": TEMPERATURE,
                "max_tokens": MAX_OUTPUT_TOKENS,
                # Generic JSON mode, not a schema: DeepSeek exposes no
                # responseSchema, so using Gemini's would make parse_error rates
                # incomparable (EVAL.md 5.3).
                "response_format": {"type": "json_object"},
                "thinking": {"type": "disabled"},
            }
        )
        return DEEPSEEK_URL, headers, body

    def parse_response(self, raw: str) -> ProviderResponse:
        doc: Any = json.loads(raw)
        usage: Any = doc.get("usage") or {}
        details: Any = usage.get("completion_tokens_details") or {}
        choices: Any = doc.get("choices") or []
        if not choices:
            return ProviderResponse(
                text=None,
                prompt_tokens=_int(usage.get("prompt_tokens")),
                completion_tokens=_int(usage.get("completion_tokens")),
                reasoning_tokens=_int(details.get("reasoning_tokens")),
                finish_reason=None,
                served_identity=doc.get("system_fingerprint"),
            )
        choice: Any = choices[0]
        content: Any = (choice.get("message") or {}).get("content")
        return ProviderResponse(
            text=None if content is None else str(content),
            prompt_tokens=_int(usage.get("prompt_tokens")),
            completion_tokens=_int(usage.get("completion_tokens")),
            reasoning_tokens=_int(details.get("reasoning_tokens")),
            finish_reason=choice.get("finish_reason"),
            served_identity=doc.get("system_fingerprint"),
        )


ADAPTERS: Final[dict[str, Adapter]] = {
    "gemini": GeminiAdapter(),
    "deepseek": DeepSeekAdapter(),
}


def _sleep_s(attempt: int) -> float:
    """Exponential backoff with jitter. Jitter matters at 294 calls only if the
    run is ever parallelised; it costs nothing to have it now."""
    return BACKOFF_BASE_S**attempt * (1.0 + random.random() * 0.25)


def call(
    adapter: Adapter,
    model: str,
    prompt: str,
    api_key: str,
    *,
    timeout_s: int = TIMEOUT_S,
    max_attempts: int = MAX_ATTEMPTS,
) -> list[Attempt]:
    """Send one request, retrying transport faults. Returns every attempt.

    The caller writes one `response_cache` row per attempt, not one per call:
    on timeout the client abandons while the provider may already have billed,
    so a dropped attempt undercounts spend and makes the failure look like a
    network problem (phase sec 7, known failure mode).
    """
    url, headers, body = adapter.build_request(model, prompt, api_key)
    data = body.encode("utf-8")
    attempts: list[Attempt] = []

    for i in range(max_attempts):
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=timeout_s) as response:
                raw = response.read().decode("utf-8", errors="replace")
                status = int(response.status)
            elapsed = int((time.monotonic() - started) * 1000)
            attempts.append(Attempt(body, raw, status, elapsed, None))
            return attempts
        # HTTPError subclasses URLError and must be caught first, or `.code` is
        # unreachable on what is actually an HTTP failure.
        except urllib.error.HTTPError as exc:
            elapsed = int((time.monotonic() - started) * 1000)
            # The error body is the response body; read it before it closes.
            raw = exc.read().decode("utf-8", errors="replace")
            status = int(exc.code)
            attempts.append(
                Attempt(body, raw, status, elapsed, f"HTTPError {status}: {exc.reason}")
            )
            if status not in RETRY_STATUSES:
                return attempts
        except (urllib.error.URLError, TimeoutError) as exc:
            # socket.timeout is TimeoutError on 3.10+, so no separate clause.
            elapsed = int((time.monotonic() - started) * 1000)
            attempts.append(
                Attempt(body, "", None, elapsed, f"{type(exc).__name__}: {exc}")
            )

        if i + 1 < max_attempts:
            time.sleep(_sleep_s(i))

    return attempts