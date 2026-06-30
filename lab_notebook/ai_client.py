from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class AISettings:
    base_url: str
    api_key: str
    model: str

    @property
    def ready(self) -> bool:
        return bool(self.base_url.strip() and self.api_key.strip() and self.model.strip())


def _candidate_urls(base_url: str) -> list[str]:
    """Endpoints to try for an OpenAI-compatible server.

    Users often paste the host without /v1; try the literal path first and
    fall back to the /v1 form instead of surfacing an opaque 404.
    """
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        return [url]
    candidates = [f"{url}/chat/completions"]
    if not url.endswith("/v1"):
        candidates.append(f"{url}/v1/chat/completions")
    return candidates


def generate_lab_draft(settings: AISettings, context: str) -> str:
    if not settings.ready:
        raise RuntimeError("AI settings are incomplete.")
    payload = {
        "model": settings.model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You help organize laboratory notebook records. "
                    "Do not invent facts. Produce a concise draft in Chinese unless the user content is English. "
                    "Use sections: Result Summary, Conclusion, Problems, Next Steps."
                ),
            },
            {"role": "user", "content": context[:12000]},
        ],
        "temperature": 0.2,
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.api_key}",
    }
    candidates = _candidate_urls(settings.base_url)
    last_error: Exception | None = None
    data = None
    for index, url in enumerate(candidates):
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and index + 1 < len(candidates):
                last_error = exc
                continue
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"AI request failed: HTTP {exc.code} {detail[:500]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"AI request failed: {exc.reason}") from exc
    if data is None:
        raise RuntimeError(f"AI request failed: {last_error}") from last_error
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("AI response did not match OpenAI-compatible format.") from exc
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("AI response did not match OpenAI-compatible format.")
    return content.strip()

