"""The opt-in gate — every expensive move calls ``ensure_enabled()`` first.

Two independent locks must both be open:
  1. ``RM_E2E_MONITOR=1`` in the environment (deliberate enable), and
  2. the selected OpenRouter key or ChatGPT plan session is usable.
"""

from __future__ import annotations

import os


class MonitorDisabled(RuntimeError):
    """Raised when a move is invoked without the monitor being enabled."""


def _key_is_configured() -> bool:
    """True when the currently selected supported provider is configured."""
    try:
        from app.chatgpt_auth import is_connected
        from app.llm import get_llm_config

        cfg = get_llm_config()
    except Exception:
        return False
    if cfg.provider == "openrouter":
        return bool(cfg.api_key)
    if cfg.provider == "chatgpt":
        return is_connected()
    return False


def ensure_enabled(*, require_key: bool = True) -> None:
    """Raise ``MonitorDisabled`` unless both locks are open.

    When ``require_key=False`` the LLM key check is skipped (use for offline
    moves such as ``update-baseline`` that need no LLM calls).
    """
    if os.environ.get("RM_E2E_MONITOR") != "1":
        raise MonitorDisabled(
            "e2e monitor is disabled by default — it makes real, billed LLM calls "
            "and boots servers. Set RM_E2E_MONITOR=1 to enable."
        )
    if require_key and not _key_is_configured():
        raise MonitorDisabled(
            "no usable OpenRouter key or ChatGPT plan session configured."
        )
