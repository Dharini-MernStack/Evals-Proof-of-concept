"""
Provider abstraction layer.

The agents don't care whether they're talking to Groq or Claude — they just
call `provider.chat(prompt, temperature)` and get JSON back. This keeps the
agent code identical across providers and lets the user pick at runtime.
"""

import json
import re
import time


def _extract_json(text: str) -> dict:
    """Pull JSON out of model output, even if wrapped in ```json fences."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return json.loads(fenced.group(1))
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError(f"Could not extract JSON from model output:\n{text[:300]}")


# ---------------------------------------------------------------------------
# GROQ
# ---------------------------------------------------------------------------
class GroqProvider:
    """Groq free tier: 30 RPM, open-source models (Llama, Qwen, gpt-oss, ...)."""

    # Role -> model. Three different families for independence.
    MODELS = {
        "writer":   "llama-3.3-70b-versatile",
        "solver":   "qwen/qwen3-32b",
        "reviewer": "openai/gpt-oss-20b",
    }

    def __init__(self, api_key: str):
        from groq import Groq
        self._client = Groq(api_key=api_key)
        # Keep references to Groq's exception classes for retry logic.
        from groq import RateLimitError, APIStatusError
        self._RateLimitError = RateLimitError
        self._APIStatusError = APIStatusError

    def chat(self, role: str, prompt: str, temperature: float = 0.7,
             max_retries: int = 3) -> dict:
        model = self.MODELS[role]
        last_err = None
        for attempt in range(max_retries):
            try:
                resp = self._client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=temperature,
                    response_format={"type": "json_object"},
                )
                return _extract_json(resp.choices[0].message.content)
            except self._RateLimitError as e:
                last_err = e
                time.sleep(2 ** attempt)
            except self._APIStatusError as e:
                if 500 <= e.status_code < 600 and attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise
        raise RuntimeError(f"Groq rate-limited after {max_retries} retries. "
                           f"Wait ~60s and try again. ({last_err})")


# ---------------------------------------------------------------------------
# ANTHROPIC (Claude)
# ---------------------------------------------------------------------------
class AnthropicProvider:
    """Anthropic Claude. Requires a paid key — no free tier like Groq has.

    We deliberately pick THREE DIFFERENT Claude variants for the three roles
    so they're not all the same model judging each other.
    """

    # Default to Sonnet + Haiku only — avoids burning Opus credits on a POC.
    # Users with Opus budget can edit this dict. Using two variants still gives
    # more independence than using the same model for all three roles.
    MODELS = {
        "writer":   "claude-sonnet-4-6",
        "solver":   "claude-haiku-4-5-20251001",
        "reviewer": "claude-sonnet-4-6",
    }

    def __init__(self, api_key: str):
        from anthropic import Anthropic
        self._client = Anthropic(api_key=api_key)
        from anthropic import RateLimitError, APIStatusError
        self._RateLimitError = RateLimitError
        self._APIStatusError = APIStatusError

    def chat(self, role: str, prompt: str, temperature: float = 0.7,
             max_retries: int = 3) -> dict:
        model = self.MODELS[role]
        # Anthropic API doesn't have a JSON-mode flag like Groq does; we rely
        # on the prompt asking for JSON + our _extract_json fallback parser.
        system = ("You are a precise assistant. "
                  "Respond with ONLY valid JSON matching the schema in the user's "
                  "message. No prose, no markdown fences.")
        last_err = None
        for attempt in range(max_retries):
            try:
                resp = self._client.messages.create(
                    model=model,
                    max_tokens=1024,
                    temperature=temperature,
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                )
                text = resp.content[0].text
                return _extract_json(text)
            except self._RateLimitError as e:
                last_err = e
                time.sleep(2 ** attempt)
            except self._APIStatusError as e:
                if 500 <= e.status_code < 600 and attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise
        raise RuntimeError(f"Anthropic rate-limited after {max_retries} retries. "
                           f"({last_err})")


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------
def make_provider(name: str, api_key: str):
    """Build a provider by name. Called once per run from the UI."""
    name = name.lower().strip()
    if name == "groq":
        return GroqProvider(api_key)
    if name in ("anthropic", "claude"):
        return AnthropicProvider(api_key)
    raise ValueError(f"Unknown provider: {name!r}. Use 'groq' or 'anthropic'.")
