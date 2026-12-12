"""Minimal OpenRouter chat client (stdlib only). Reads OPENROUTER_API_KEY from env / .env."""
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from rag import config

URL = "https://openrouter.ai/api/v1/chat/completions"


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    model: str
    cost_usd: float
    prompt_tokens: int
    completion_tokens: int


def chat(model: str, messages: list[dict], max_tokens: int = config.MAX_TOKENS,
         temperature: float = config.TEMPERATURE, timeout: float = config.LLM_TIMEOUT_S) -> LLMResult:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise LLMError("OPENROUTER_API_KEY is not set")
    body = json.dumps({
        "model": model, "messages": messages, "max_tokens": max_tokens,
        "temperature": temperature, "usage": {"include": True},
    }).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise LLMError(f"HTTP {e.code} from OpenRouter: {e.read()[:200]!r}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LLMError(f"network error / timeout: {e}") from e
    if "error" in data:
        raise LLMError(str(data["error"])[:200])
    usage = data.get("usage") or {}
    choice = data["choices"][0]
    text = choice["message"].get("content") or ""
    if not text.strip():
        # An empty completion (e.g. output budget consumed by reasoning) must not be shown as an answer.
        raise LLMError(f"empty completion from {model} (finish_reason={choice.get('finish_reason')})")
    return LLMResult(
        text=text,
        model=data.get("model", model),
        cost_usd=float(usage.get("cost") or 0.0),
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
    )
