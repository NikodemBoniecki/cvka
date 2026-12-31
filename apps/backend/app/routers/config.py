"""LLM configuration endpoints."""

import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException

from app import chatgpt_inference
from app.chatgpt_auth import ChatGPTNotConnectedError
from app.config import (
    DEFAULT_LLM_MODEL,
    DEFAULT_LLM_PROVIDER,
    _read_config_json,
    get_config_path,
    save_config_file,
    settings,
)
from app.config_cache import invalidate_config_cache
from app.database import db
from app.llm import (
    LLMConfig,
    check_llm_health,
    get_llm_config,
)
from app.prompts import (
    ACTIVE_IMPROVE_PROMPT_IDS,
    DEFAULT_IMPROVE_PROMPT_ID,
    IMPROVE_PROMPT_OPTIONS,
    validate_prompt_placeholders,
)
from app.prompts.templates import COVER_LETTER_PROMPT, OUTREACH_MESSAGE_PROMPT
from app.schemas import (
    FeatureConfigRequest,
    FeatureConfigResponse,
    FeaturePromptsRequest,
    FeaturePromptsResponse,
    LanguageConfigRequest,
    LanguageConfigResponse,
    LLMConfigRequest,
    LLMConfigResponse,
    PromptConfigRequest,
    PromptConfigResponse,
    PromptOption,
    ResetDatabaseRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/config", tags=["Configuration"])

ACTIVE_LLM_PROVIDERS = frozenset({"openrouter", "chatgpt"})


def _require_single_user_mode() -> None:
    """Keep file-backed operator settings from being changed by public accounts."""
    if settings.auth_enabled:
        raise HTTPException(
            status_code=403,
            detail="Shared deployment settings can only be changed by the operator.",
        )


def _get_config_path() -> Path:
    """Get path to config storage file."""
    return get_config_path()


def _load_config() -> dict:
    """Load the non-secret settings snapshot."""
    return _read_config_json()


def _save_config(config: dict) -> None:
    """Save non-secret config (keys stripped) and invalidate the shared cache."""
    save_config_file(config)
    invalidate_config_cache()


def _get_prompt_options() -> list[PromptOption]:
    """Return available prompt options for resume tailoring."""
    return [
        PromptOption(**option)
        for option in IMPROVE_PROMPT_OPTIONS
        if option["id"] in ACTIVE_IMPROVE_PROMPT_IDS
    ]


async def _log_llm_health_check(config: LLMConfig) -> None:
    """Run a best-effort health check and log outcome without affecting API responses."""
    try:
        health = await check_llm_health(config)
        if not health.get("healthy", False):
            logging.warning(
                "LLM config saved but health check failed",
                extra={"provider": config.provider, "model": config.model},
            )
    except Exception:
        logging.exception(
            "LLM config saved but health check raised exception",
            extra={"provider": config.provider, "model": config.model},
        )


@router.get("/llm-api-key", response_model=LLMConfigResponse)
async def get_llm_config_endpoint() -> LLMConfigResponse:
    """Get the active provider and model. These providers use no user API key."""
    config = get_llm_config()
    return LLMConfigResponse(
        provider=config.provider,
        model=config.model,
        api_key="",
        api_base=None,
        reasoning_effort=config.reasoning_effort,
    )


@router.put("/llm-api-key", response_model=LLMConfigResponse)
async def update_llm_config(
    request: LLMConfigRequest,
    background_tasks: BackgroundTasks,
) -> LLMConfigResponse:
    """Save the selected shared OpenRouter or locally signed-in ChatGPT plan."""
    _require_single_user_mode()
    stored = _load_config()
    provider = request.provider or stored.get("provider", DEFAULT_LLM_PROVIDER)
    if provider == "default":
        provider = DEFAULT_LLM_PROVIDER
    if provider not in ACTIVE_LLM_PROVIDERS:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_provider",
                "message": "Only OpenRouter and ChatGPT plan are supported.",
            },
        )

    if request.api_base:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "custom_endpoint_disabled",
                "message": "Custom endpoints are not enabled for these providers.",
            },
        )

    if provider == "openrouter":
        if request.model not in {None, DEFAULT_LLM_MODEL}:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "model_temporarily_disabled",
                    "message": f"{DEFAULT_LLM_MODEL} is the active OpenRouter model.",
                },
            )
        model = DEFAULT_LLM_MODEL
    else:
        if not request.model:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "chatgpt_model_required",
                    "message": "Select a ChatGPT model.",
                },
            )
        try:
            available_models = await chatgpt_inference.list_models()
        except ChatGPTNotConnectedError as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "chatgpt_not_connected",
                    "message": "Sign in with ChatGPT first.",
                },
            ) from exc
        available_slugs = {item["slug"] for item in available_models}
        if request.model not in available_slugs:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "chatgpt_model_unavailable",
                    "message": "Choose a model available to your ChatGPT account.",
                },
            )
        model = request.model

    stored["provider"] = provider
    stored["model"] = model
    stored.pop("api_base", None)
    stored.pop("api_base_key_binding", None)
    # Keep one predictable MVP setting; the request field remains in the
    # schema so a selector can return in a later iteration.
    stored["reasoning_effort"] = "medium"

    _save_config(stored)
    # OpenRouter is always operator-managed; never keep a user-supplied key for it.
    active_config = get_llm_config()
    background_tasks.add_task(_log_llm_health_check, active_config)

    return LLMConfigResponse(
        provider=provider,
        model=model,
        api_key="",
        api_base=None,
        reasoning_effort=active_config.reasoning_effort,
    )


@router.post("/llm-test")
async def test_llm_connection(request: LLMConfigRequest | None = None) -> dict:
    """Test LLM connection with provided or stored configuration.

    If request body is provided, tests with those values (for pre-save testing).
    Otherwise, tests with the currently saved configuration.
    """
    test_provider = (
        request.provider if request and request.provider else get_llm_config().provider
    )
    if test_provider == "default":
        test_provider = DEFAULT_LLM_PROVIDER
    if test_provider not in ACTIVE_LLM_PROVIDERS:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_provider",
                "message": "Only OpenRouter and ChatGPT plan are supported.",
            },
        )

    # In authenticated deployments, users may test the operator-managed
    # OpenRouter connection. Testing a shared ChatGPT plan remains restricted
    # to single-user/operator mode.
    if test_provider != "openrouter":
        _require_single_user_mode()

    if request and request.api_base:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "custom_endpoint_disabled",
                "message": "Custom endpoints are not enabled for these providers.",
            },
        )

    test_model = request.model if request and request.model else get_llm_config().model
    if test_provider == "openrouter":
        if request and request.model not in {None, DEFAULT_LLM_MODEL}:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "model_temporarily_disabled",
                    "message": f"{DEFAULT_LLM_MODEL} is the active OpenRouter model.",
                },
            )
        test_model = DEFAULT_LLM_MODEL
    elif request and request.api_key:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "chatgpt_key_not_supported",
                "message": "ChatGPT uses Sign in with ChatGPT.",
            },
        )
    config = LLMConfig(
        provider=test_provider,
        model=test_model,
        api_key=(settings.openrouter_api_key if test_provider == "openrouter" else ""),
        api_base=None,
        reasoning_effort="medium",
        comparison_mode=test_provider in {"openrouter", "chatgpt"},
    )

    test_prompt = "Hi"
    return await check_llm_health(config, include_details=True, test_prompt=test_prompt)


@router.get("/features", response_model=FeatureConfigResponse)
async def get_feature_config() -> FeatureConfigResponse:
    """Optional generated documents are disabled in the MVP."""
    return FeatureConfigResponse()


@router.put("/features", response_model=FeatureConfigResponse)
async def update_feature_config(
    _request: FeatureConfigRequest,
) -> FeatureConfigResponse:
    """Keep optional generated documents disabled, including stale saved flags."""
    _require_single_user_mode()
    return FeatureConfigResponse()


# Supported languages for i18n
SUPPORTED_LANGUAGES = ["pl", "en", "es", "zh", "ja", "pt", "fr", "ko"]


@router.get("/language", response_model=LanguageConfigResponse)
async def get_language_config() -> LanguageConfigResponse:
    """Get current language configuration."""
    stored = _load_config()

    # Support legacy single 'language' field migration
    legacy_language = stored.get("language", "pl")

    return LanguageConfigResponse(
        ui_language=stored.get("ui_language", legacy_language),
        content_language="pl",
        supported_languages=SUPPORTED_LANGUAGES,
    )


@router.put("/language", response_model=LanguageConfigResponse)
async def update_language_config(
    request: LanguageConfigRequest,
) -> LanguageConfigResponse:
    """Update language configuration."""
    _require_single_user_mode()
    stored = _load_config()

    # Validate and update UI language
    if request.ui_language is not None:
        if request.ui_language not in SUPPORTED_LANGUAGES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported UI language: {request.ui_language}. Supported: {SUPPORTED_LANGUAGES}",
            )
        stored["ui_language"] = request.ui_language

    # Old versions stored a separate generated-content locale. The MVP uses
    # Polish for generated documents, so discard that stale setting.
    stored.pop("content_language", None)

    # Save config
    _save_config(stored)

    # Support legacy single 'language' field migration
    legacy_language = stored.get("language", "pl")

    return LanguageConfigResponse(
        ui_language=stored.get("ui_language", legacy_language),
        content_language="pl",
        supported_languages=SUPPORTED_LANGUAGES,
    )


@router.get("/prompts", response_model=PromptConfigResponse)
async def get_prompt_config() -> PromptConfigResponse:
    """Get current prompt configuration for resume tailoring."""
    stored = _load_config()
    options = _get_prompt_options()
    option_ids = {option.id for option in options}
    default_prompt_id = stored.get("default_prompt_id", DEFAULT_IMPROVE_PROMPT_ID)
    if default_prompt_id not in option_ids:
        default_prompt_id = DEFAULT_IMPROVE_PROMPT_ID

    return PromptConfigResponse(
        default_prompt_id=default_prompt_id,
        prompt_options=options,
    )


@router.put("/prompts", response_model=PromptConfigResponse)
async def update_prompt_config(
    request: PromptConfigRequest,
) -> PromptConfigResponse:
    """Update prompt configuration for resume tailoring."""
    _require_single_user_mode()
    stored = _load_config()
    options = _get_prompt_options()
    option_ids = {option.id for option in options}

    if request.default_prompt_id is not None:
        if request.default_prompt_id not in option_ids:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Unsupported prompt id: "
                    f"{request.default_prompt_id}. Supported: {sorted(option_ids)}"
                ),
            )
        stored["default_prompt_id"] = request.default_prompt_id

    _save_config(stored)

    default_prompt_id = stored.get("default_prompt_id", DEFAULT_IMPROVE_PROMPT_ID)
    if default_prompt_id not in option_ids:
        default_prompt_id = DEFAULT_IMPROVE_PROMPT_ID

    return PromptConfigResponse(
        default_prompt_id=default_prompt_id,
        prompt_options=options,
    )


@router.get("/feature-prompts", response_model=FeaturePromptsResponse)
async def get_feature_prompts() -> FeaturePromptsResponse:
    """Get custom feature prompts (cover letter, outreach message).

    Empty strings mean "use default". The ``*_default`` fields expose the
    built-in prompts so the UI can show them as placeholder text without
    duplicating the content client-side.
    """
    stored = _load_config()
    return FeaturePromptsResponse(
        cover_letter_prompt=stored.get("cover_letter_prompt", "") or "",
        outreach_message_prompt=stored.get("outreach_message_prompt", "") or "",
        cover_letter_default=COVER_LETTER_PROMPT,
        outreach_message_default=OUTREACH_MESSAGE_PROMPT,
    )


@router.put("/feature-prompts", response_model=FeaturePromptsResponse)
async def update_feature_prompts(
    request: FeaturePromptsRequest,
) -> FeaturePromptsResponse:
    """Update custom feature prompts.

    Non-empty prompts are validated for the three required placeholders
    (``{job_description}``, ``{resume_data}``, ``{output_language}``).
    Missing placeholders return a 422 with a structured detail so the UI
    can list exactly which ones are absent. Empty strings clear the
    override — persisted as ``""`` so runtime resolution falls back to the
    built-in default.
    """
    _require_single_user_mode()
    stored = _load_config()

    if request.cover_letter_prompt is not None:
        prompt = request.cover_letter_prompt.strip()
        if prompt:
            missing = validate_prompt_placeholders(prompt)
            if missing:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "missing_placeholders",
                        "field": "cover_letter_prompt",
                        "missing": missing,
                    },
                )
        stored["cover_letter_prompt"] = prompt

    if request.outreach_message_prompt is not None:
        prompt = request.outreach_message_prompt.strip()
        if prompt:
            missing = validate_prompt_placeholders(prompt)
            if missing:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "missing_placeholders",
                        "field": "outreach_message_prompt",
                        "missing": missing,
                    },
                )
        stored["outreach_message_prompt"] = prompt

    _save_config(stored)

    return FeaturePromptsResponse(
        cover_letter_prompt=stored.get("cover_letter_prompt", "") or "",
        outreach_message_prompt=stored.get("outreach_message_prompt", "") or "",
        cover_letter_default=COVER_LETTER_PROMPT,
        outreach_message_default=OUTREACH_MESSAGE_PROMPT,
    )


@router.post("/reset")
async def reset_database_endpoint(request: ResetDatabaseRequest) -> dict:
    """Reset the database and clear all data.

    WARNING: This action is irreversible. It will:
    1. Truncate all database tables (resumes, jobs, improvements)
    2. Delete all uploaded files

    Requires confirmation token for safety.

    Args:
        request: Request body containing confirmation token

    Returns:
        Success message

    Note:
        This is a local-only endpoint for single-user deployments.
        In production/multi-user scenarios, add proper authentication.
    """
    if request.confirm != "RESET_ALL_DATA":
        raise HTTPException(
            status_code=400,
            detail="Confirmation required. Pass confirm=RESET_ALL_DATA in request body.",
        )
    await db.reset_database()
    return {"message": "Database and all data have been reset successfully"}
