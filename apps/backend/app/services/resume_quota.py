"""OpenRouter-only lifetime quota for creating resume documents."""

from app.llm import get_llm_config

OPENROUTER_RESUME_CREATION_LIMIT = 10


class ResumeCreationLimitError(Exception):
    """Raised when this account has used all OpenRouter resume creations."""

    def __init__(
        self,
        used: int,
        limit: int = OPENROUTER_RESUME_CREATION_LIMIT,
    ) -> None:
        self.used = used
        self.limit = limit
        super().__init__(str(self))

    def __str__(self) -> str:
        return (
            f"This account has reached its limit of {self.limit} resumes created "
            "with OpenRouter. Switch to the ChatGPT plan provider to continue."
        )


def openrouter_quota_enabled() -> bool:
    """Whether new resume creations use the limited OpenRouter allowance."""
    return get_llm_config().provider == "openrouter"
