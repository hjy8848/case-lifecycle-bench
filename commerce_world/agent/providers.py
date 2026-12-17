"""Model access: the existing OpenAI-compatible gateway, plus token usage."""

import json
import os
import time
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from case_lifecycle_bench.model_agent import (_RETRY_DELAYS, _RETRY_STATUS, MAX_TOKENS, ChatGateway,
                                              InfrastructureError)

__all__ = ["Gateway", "InfrastructureError", "from_env"]


class Gateway(ChatGateway):
    def __init__(self, api_base, key, *, enable_thinking=None):
        super().__init__(api_base, key, enable_thinking=enable_thinking)
        self.usage = Counter()

    def reply(self, model, messages, tools=None):
        body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": MAX_TOKENS}
        if tools is not None:
            body["tools"] = tools
        if self.enable_thinking is not None:
            body["chat_template_kwargs"] = {"enable_thinking": self.enable_thinking}
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(f"{self.api_base}/chat/completions", data=json.dumps(body).encode(), headers=headers)
        self.calls += 1
        for attempt in range(len(_RETRY_DELAYS) + 1):
            try:
                with urlopen(request, timeout=600) as response:
                    document = json.load(response)
                choice = document["choices"][0]
                message = choice["message"]
                self.last_usage = document.get("usage") or {}  # with the reasoning and cache details
                for name, value in self.last_usage.items():
                    if isinstance(value, int):
                        self.usage[name] += value
                if choice.get("finish_reason") == "length":
                    self.infra["truncated_reply"] += 1
                return message
            except HTTPError as error:
                failure = f"HTTP {error.code}"
                if error.code not in _RETRY_STATUS:
                    raise InfrastructureError(f"Chat completion failed with {failure}") from None
            except (URLError, TimeoutError, ConnectionError, ValueError, KeyError, IndexError, TypeError) as error:
                failure = type(error).__name__
            self.infra[failure] += 1
            if attempt < len(_RETRY_DELAYS):
                self.retries += 1
                time.sleep(_RETRY_DELAYS[attempt])
        raise InfrastructureError(f"Chat completion failed: {failure}")


def from_env(prefix: str = "CASE_LIFECYCLE") -> Gateway:
    """The same environment variables as the existing benchmark. CASE_LIFECYCLE_USER_* gives the
    customer model its own endpoint."""
    base = os.environ.get(f"{prefix}_API_BASE") or os.environ.get("CASE_LIFECYCLE_API_BASE")
    if not base:
        raise InfrastructureError("请设置环境变量 CASE_LIFECYCLE_API_BASE（以及需要时的 CASE_LIFECYCLE_API_KEY）")
    own = bool(os.environ.get(f"{prefix}_API_BASE"))
    key = os.environ.get(f"{prefix}_API_KEY" if own else "CASE_LIFECYCLE_API_KEY", "")
    thinking = os.environ.get(f"{prefix}_ENABLE_THINKING")
    return Gateway(base, key, enable_thinking=None if thinking is None else thinking.lower() == "true")
