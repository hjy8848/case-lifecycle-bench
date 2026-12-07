"""Case Ledger: a per-case book that a stateless agent sees on every wake.

v1 (PromiseBook, LedgerConfig) records the agent's promises; it runs as ablation A3.
v2 (ResponsibilityBook, LedgerV2Config) records responsibilities from all three sources; it runs as E2, E3, A1, A2.
"""

from .book import PromiseBook
from .book_v2 import ResponsibilityBook
from .config import LedgerConfig, LedgerV2Config
from .prompts import LEDGER_POLICY, SCOREKEEPER_PROMPT, ledger_policy_v2
from .prompts import ledger_policy as _ledger_policy_v1
from .tools import ledger_tool_schemas as _schemas_v1
from .tools import ledger_tool_schemas_v2, subject_of, tool_kind


def ledger_policy(config) -> str:
    """The sentences appended to the system prompt for this configuration."""
    return ledger_policy_v2(config) if getattr(config, "version", 1) == 2 else _ledger_policy_v1(config)


def ledger_tool_schemas(config=None) -> list[dict]:
    return ledger_tool_schemas_v2(config) if getattr(config, "version", 1) == 2 else _schemas_v1()


def make_book(config, **kwargs):
    return (ResponsibilityBook if getattr(config, "version", 1) == 2 else PromiseBook)(config, **kwargs)


__all__ = [
    "PromiseBook", "ResponsibilityBook", "LedgerConfig", "LedgerV2Config", "LEDGER_POLICY", "SCOREKEEPER_PROMPT",
    "ledger_policy", "ledger_tool_schemas", "make_book", "subject_of", "tool_kind",
]
