"""SQLAlchemy ORM models for CVKA.

A single declarative ``Base`` backs all active tables (doc tables migrated from
TinyDB plus ``applications``). The facade in
``app/database.py`` converts ORM rows to plain dicts so the rest of the app
never sees ORM objects — preserving the TinyDB-era contracts.
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.tenancy import TenantOwned


def _utcnow_iso() -> str:
    """Return the current UTC time as an ISO-8601 string.

    Timestamps are stored as strings (not native datetimes) to preserve the
    TinyDB-era behavior: code compares them lexically and returns them to
    clients verbatim.
    """
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    """Declarative base shared by every table."""


class Resume(Base, TenantOwned):
    """A resume document (master or tailored)."""

    __tablename__ = "resumes"

    resume_id: Mapped[str] = mapped_column(String, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String, default="md")
    filename: Mapped[str | None] = mapped_column(String, nullable=True)
    is_master: Mapped[bool] = mapped_column(Boolean, default=False)
    # Exactly one master is the default tailoring source (enforced by the partial
    # unique index below plus Database invariants: default implies is_master).
    is_default_master: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    parent_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # Tailoring strategy used to produce this resume; NULL for source resumes
    # and tailored resumes created before mode tracking was introduced.
    prompt_id: Mapped[str | None] = mapped_column(String, nullable=True)
    processed_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Candidate attestations are separate from the CV text and survive tailoring.
    confirmed_skills: Mapped[list | None] = mapped_column(JSON, nullable=True)
    processing_status: Mapped[str] = mapped_column(String, default="pending")
    processing_token: Mapped[str | None] = mapped_column(String, nullable=True)
    cover_letter: Mapped[str | None] = mapped_column(Text, nullable=True)
    outreach_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    interview_prep: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    # original_markdown has *absence* semantics in the TinyDB era: the key was
    # omitted entirely when None. The facade reproduces that by only emitting
    # the key when this column is non-null.
    original_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The resume's formatting (template, margins, fonts...); None until the user
    # formats it in the builder, which means the default template.
    template_settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)

    __table_args__ = (
        # Many masters (career tracks) may exist; at most one is the default.
        Index(
            "ux_resumes_single_default_master",
            "is_default_master",
            unique=True,
            sqlite_where=text("is_default_master = 1 AND user_id IS NULL"),
            postgresql_where=text("is_default_master AND user_id IS NULL"),
        ),
        Index(
            "ux_resumes_single_default_master_per_user",
            "user_id",
            "is_default_master",
            unique=True,
            sqlite_where=text("is_default_master = 1 AND user_id IS NOT NULL"),
            postgresql_where=text("is_default_master AND user_id IS NOT NULL"),
        ),
    )


class ResumeCreationUsage(Base):
    """Lifetime OpenRouter resume-creation usage for one CVKA account."""

    __tablename__ = "resume_creation_usage"

    account_key: Mapped[str] = mapped_column(String, primary_key=True)
    created_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class Job(Base, TenantOwned):
    """A job description.

    Only the stable columns are first-class; everything the pipeline attaches
    dynamically (``job_keywords``, ``job_keywords_hash``, ``preview_hash``,
    ``preview_hashes``, ``preview_prompt_id``, ``company``, ``role``) lives in
    ``metadata_json``. The facade flattens that map to top-level keys on read
    and merges non-core keys into it on update, reproducing TinyDB semantics.
    """

    __tablename__ = "jobs"

    job_id: Mapped[str] = mapped_column(String, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    resume_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Improvement(Base, TenantOwned):
    """A tailoring result linking an original resume, a tailored resume, and a job."""

    __tablename__ = "improvements"

    request_id: Mapped[str] = mapped_column(String, primary_key=True)
    original_resume_id: Mapped[str] = mapped_column(String)
    tailored_resume_id: Mapped[str] = mapped_column(String, index=True)
    job_id: Mapped[str] = mapped_column(String)
    improvements: Mapped[list] = mapped_column(JSON, default=list)
    # Last calculated ATS score against this job: {"score": {...}, "calculated_at": iso}.
    ats_score: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Keywords the user forced into this resume (they lead interview prep).
    forced_keywords: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class TailoringPreview(Base, TenantOwned):
    """An accepted preview, bounded confirmation claim and immutable result."""

    __tablename__ = "tailoring_previews"
    __table_args__ = (
        Index(
            "ix_preview_compatibility",
            "source_id",
            "job_id",
            "payload_hash",
            "created_at",
        ),
    )

    improvements: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, nullable=True
    )
    # Condensed source used by harness bullet selection; NULL = full source.
    source_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    billing_operation_id: Mapped[str | None] = mapped_column(String, nullable=True)

    prompt_id: Mapped[str | None] = mapped_column(String, nullable=True)

    preview_id: Mapped[str] = mapped_column(String, primary_key=True)
    source_id: Mapped[str] = mapped_column(String, index=True)
    job_id: Mapped[str] = mapped_column(String, index=True)
    payload_hash: Mapped[str] = mapped_column(String)
    source_hash: Mapped[str] = mapped_column(String)
    job_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str] = mapped_column(String, index=True)
    result_resume_id: Mapped[str | None] = mapped_column(
        String, nullable=True, index=True
    )
    claim_token: Mapped[str | None] = mapped_column(String, nullable=True)
    claim_expires_at: Mapped[str | None] = mapped_column(String, nullable=True)
    response_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class Application(Base, TenantOwned):
    """A Kanban application-tracker card."""

    __tablename__ = "applications"
    __table_args__ = (
        # Concurrency-safe dedupe: a card is unique per (job, applied resume).
        # The app-level select-then-insert relies on this to collapse races.
        UniqueConstraint("job_id", "resume_id", name="uq_application_job_resume"),
    )

    application_id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[str] = mapped_column(String, index=True)
    # The applied/tailored resume shown in the modal and opened by "Edit".
    resume_id: Mapped[str] = mapped_column(String, index=True)
    # Optional base resume the tailored one descends from (powers "stack" grouping).
    master_resume_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="applied", index=True)
    company: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    applied_at: Mapped[str | None] = mapped_column(String, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class QueueItem(Base, TenantOwned):
    """An individual job tailoring request in the sequential processing queue."""

    __tablename__ = "queue_items"

    item_id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str] = mapped_column(String, index=True)
    job_description: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String, default="")
    company: Mapped[str] = mapped_column(String, default="")
    job_req_id: Mapped[str] = mapped_column(String, default="")
    source_url: Mapped[str] = mapped_column(String, default="", server_default="")
    visible_in_queue: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    status: Mapped[str] = mapped_column(String, default="pending", index=True)
    job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tailored_resume_id: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    rate_limit_seconds: Mapped[float] = mapped_column(Float, default=5.0)
    max_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_id: Mapped[str | None] = mapped_column(String, nullable=True)
    heavy_strength: Mapped[str] = mapped_column(
        String, default="safe", server_default="safe", nullable=False
    )
    heavy_answers: Mapped[list | None] = mapped_column(JSON, nullable=True)
    heavy_plus_analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    duration_started_at: Mapped[str | None] = mapped_column(
        String, nullable=True, default=_utcnow_iso
    )
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class QueueBatch(Base, TenantOwned):
    """Durable ordered multi-offer tailoring operation and question checkpoints."""

    __tablename__ = "queue_batches"

    batch_id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str] = mapped_column(String, default="pending", index=True)
    active_index: Mapped[int] = mapped_column(Integer, default=0)
    prompt_id: Mapped[str] = mapped_column(String, default="heavy")
    max_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rate_limit_seconds: Mapped[float] = mapped_column(Float, default=0)
    heavy_strength: Mapped[str] = mapped_column(String, default="safe")
    offers: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class User(Base):
    """An account created by an external OpenID Connect provider."""

    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    email: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    display_name: Mapped[str] = mapped_column(String, default="")
    profile_picture_url: Mapped[str | None] = mapped_column(String, nullable=True)
    profile_photo_data_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class OAuthIdentity(Base):
    """A provider subject linked to one CVKA account."""

    __tablename__ = "oauth_identities"
    __table_args__ = (UniqueConstraint("provider", "subject"),)

    identity_id: Mapped[str] = mapped_column(String, primary_key=True)
    provider: Mapped[str] = mapped_column(String)
    subject: Mapped[str] = mapped_column(String)
    user_id: Mapped[str] = mapped_column(String, index=True)


class OAuthAttempt(Base):
    """Short-lived PKCE transaction consumed by exactly one OAuth callback."""

    __tablename__ = "oauth_attempts"

    state_hash: Mapped[str] = mapped_column(String, primary_key=True)
    provider: Mapped[str] = mapped_column(String)
    nonce: Mapped[str] = mapped_column(String)
    verifier: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str] = mapped_column(String, index=True)


class LoginSession(Base):
    """Revocable browser session; only a hash of the cookie is persisted."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    provider: Mapped[str | None] = mapped_column(String, nullable=True)
    expires_at: Mapped[str] = mapped_column(String, index=True)


class BillingAccount(Base):
    """Lifetime match-credit balance and separately expiring AI access."""

    __tablename__ = "billing_accounts"

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    promo_221_redeemed_at: Mapped[str | None] = mapped_column(String, nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    model_features_expires_at: Mapped[str | None] = mapped_column(String, nullable=True)


class BillingSubscription(Base):
    """Locally verified Stripe subscription state for one CVKA account."""

    __tablename__ = "billing_subscriptions"

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    stripe_customer_id: Mapped[str | None] = mapped_column(String, nullable=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(
        String, nullable=True, unique=True
    )
    plan_id: Mapped[str] = mapped_column(String, default="free")
    status: Mapped[str] = mapped_column(String, default="inactive")
    current_period_start: Mapped[str | None] = mapped_column(String, nullable=True)
    current_period_end: Mapped[str | None] = mapped_column(String, nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class MatchUsage(Base):
    """Idempotent match reservation ledger, with the consumed credit source."""

    __tablename__ = "match_usage"
    __table_args__ = (UniqueConstraint("user_id", "operation_id"),)

    usage_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    operation_id: Mapped[str] = mapped_column(String)
    period_start: Mapped[str] = mapped_column(String)
    credit_source: Mapped[str | None] = mapped_column(String, nullable=True)
    credit_purchase_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="reserved")
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class MatchPreparation(Base):
    """Idempotent checkpoint for match preparation before queueing or preview."""

    __tablename__ = "match_preparations"
    __table_args__ = (UniqueConstraint("user_id", "operation_id"),)

    preparation_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    operation_id: Mapped[str] = mapped_column(String)
    fingerprint: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="running")
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class BillingPackagePurchase(Base):
    """One verified one-time Stripe purchase and its remaining match credits."""

    __tablename__ = "billing_package_purchases"

    purchase_id: Mapped[str] = mapped_column(String, primary_key=True)
    checkout_session_id: Mapped[str] = mapped_column(String, unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    package_id: Mapped[str] = mapped_column(String)
    match_count: Mapped[int] = mapped_column(Integer)
    matches_remaining: Mapped[int] = mapped_column(Integer)
    amount_total: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String)
    paid_at: Mapped[str] = mapped_column(String)
    ai_access_until: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class AIFeatureAction(Base):
    """One user-visible non-matching AI action inside a paid access window."""

    __tablename__ = "ai_feature_actions"
    __table_args__ = (UniqueConstraint("user_id", "operation_id"),)

    action_id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    window_id: Mapped[str] = mapped_column(String, index=True)
    operation_id: Mapped[str] = mapped_column(String)
    action_name: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="reserved")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    web_search_requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    web_search_reservations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)
    updated_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class StripeWebhookEvent(Base):
    """Webhook event IDs already applied, for Stripe at-least-once delivery."""

    __tablename__ = "stripe_webhook_events"

    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    processed_at: Mapped[str] = mapped_column(String, default=_utcnow_iso)


class AdminBootstrap(Base):
    """One atomic claim slot for the first Google-authenticated administrator."""

    __tablename__ = "admin_bootstrap"

    bootstrap_id: Mapped[str] = mapped_column(String, primary_key=True)
    granted_user_id: Mapped[str | None] = mapped_column(String, nullable=True)
    consumed_at: Mapped[str | None] = mapped_column(String, nullable=True)
