from __future__ import annotations

import json
import requests
from dataclasses import dataclass


@dataclass
class LLMConfig:
    endpoint: str
    model: str
    max_tokens: int
    temperature: float


class LlamaCppClient:
    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        # Accept either a base URL or the full chat completions URL
        base = config.endpoint.rstrip("/")
        if "/v1/chat/completions" in base:
            self._chat_url = base
        elif base.endswith("/completion"):
            base = base[: -len("/completion")]
            self._chat_url = f"{base}/v1/chat/completions"
        else:
            self._chat_url = f"{base}/v1/chat/completions"

    def complete(self, prompt: str) -> str:
        """Send prompt as a chat message and return the assistant reply text."""
        if not self.config.endpoint:
            return ""

        # Split on the first blank line: everything before = system context,
        # everything after = the actual user query.  If there's no blank line,
        # treat the whole prompt as the user message.
        parts = prompt.split("\n\n", 1)
        if len(parts) == 2:
            system_msg = parts[0].strip()
            user_msg = parts[1].strip()
        else:
            system_msg = "You are a clinical AI assistant for bone marrow transplant coordination."
            user_msg = prompt.strip()

        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }

        resp = requests.post(self._chat_url, json=payload, timeout=180)
        resp.raise_for_status()
        data = resp.json()

        # OpenAI-compatible chat response
        if isinstance(data, dict) and "choices" in data and data["choices"]:
            result = str(data["choices"][0].get("message", {}).get("content", ""))
        elif isinstance(data, dict) and "content" in data:
            result = str(data["content"])
        else:
            result = json.dumps(data)

        if result and not result.strip().startswith("{"):
            # Strip markdown fences before deciding whether to warn
            import re as _re
            stripped = _re.sub(r"^```[a-zA-Z]*\n?", "", result.strip())
            stripped = _re.sub(r"\n?```$", "", stripped.strip())
            if not stripped.strip().startswith("{"):
                print(f"[llm] WARNING: unexpected response start: {result[:200]!r}")
        return result
