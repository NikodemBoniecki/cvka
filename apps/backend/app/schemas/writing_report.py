"""Writing-quality report models (no ResumeData dependency, so models.py can use them)."""

from typing import Literal

from pydantic import BaseModel, Field

WritingRule = Literal[
    "em_dash",
    "weak_opener",
    "no_outcome",
    "first_person",
    "ai_phrase",
    "repeated_opener",
    "duplicate_opener",
    "unsupported_summary_claim",
    "unclear_ownership",
    "split_recommended",
    "contextual_fluff",
    "long_bullet",
    "summary_length",
    "summary_sentences",
    "mixed_voice",
]


class WritingFinding(BaseModel):
    """One problem in one bullet (or the summary)."""

    path: str
    rule: WritingRule
    severity: Literal["hard", "soft"]
    excerpt: str = ""


class CriticNote(BaseModel):
    """The AI critic's note on one bullet."""

    path: str
    note: str


class RewriteRejection(BaseModel):
    """A proposed rewrite that was not applied, with a user-facing reason code."""

    path: str
    reason: Literal[
        "invalid_change",
        "not_targeted",
        "duplicate",
        "invalid_text",
        "fact_check",
        "hard_rule",
        "apply_refused",
    ]


class WritingScoreDimensions(BaseModel):
    style: int | None = None
    specificity: int | None = None
    concision: int | None = None


class KeywordCoverage(BaseModel):
    score: int
    matched_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)


class WritingReport(BaseModel):
    """Writing quality of a resume, with deterministic and optional critic findings."""

    score: int | None = None
    before_score: int | None = None
    findings: list[WritingFinding] = Field(default_factory=list)
    critic_notes: list[CriticNote] = Field(default_factory=list)
    rewritten_paths: list[str] = Field(default_factory=list)
    rejected_rewrites: int = 0
    rejection_reasons: list[RewriteRejection] = Field(default_factory=list)
    score_dimensions: WritingScoreDimensions = Field(
        default_factory=WritingScoreDimensions
    )
    keyword_coverage: KeywordCoverage | None = None


class KeywordPlacement(BaseModel):
    keyword: str
    paths: list[str] = Field(default_factory=list)
