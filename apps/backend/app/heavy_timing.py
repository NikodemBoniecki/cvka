"""Context shared by heavy rewrite progress tracking and LLM instrumentation."""

from contextvars import ContextVar

HEAVY_TIMING_CONTEXT: ContextVar[tuple[str, str] | None] = ContextVar(
    "heavy_timing_context", default=None
)


def current_heavy_timing_context() -> tuple[str, str] | None:
    """Return the active heavy rewrite trace id and stage, if being measured."""
    return HEAVY_TIMING_CONTEXT.get()
