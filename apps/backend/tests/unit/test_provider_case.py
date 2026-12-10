"""LLM provider names are case- and whitespace-insensitive.

Provider names are normalized for case and whitespace. The supported runtime
providers are OpenRouter and ChatGPT; retired providers fall back to OpenRouter.
"""

import json

import pytest

import app.config as config_module
from app.config import Settings
from app.llm import LLMConfig, get_llm_config
from app.schemas.models import LLMConfigRequest

PROVIDER_SPELLINGS = [(" OpenRouter ", "openrouter"), ("ChatGPT", "chatgpt")]


@pytest.mark.parametrize(("raw", "expected"), PROVIDER_SPELLINGS)
def test_settings_accepts_provider_in_any_case(raw: str, expected: str) -> None:
    assert Settings(llm_provider=raw).llm_provider == expected


def test_llm_provider_env_var_in_any_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "Anthropic")

    assert Settings(_env_file=None).llm_provider == "openrouter"


def test_retired_provider_setting_falls_back_to_openrouter() -> None:
    assert Settings(llm_provider="Anthropic").llm_provider == "openrouter"


def test_config_json_provider_is_normalised() -> None:
    path = config_module.get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"provider": " OpenRouter "}))

    assert get_llm_config().provider == "openrouter"


@pytest.mark.parametrize(("raw", "expected"), PROVIDER_SPELLINGS)
def test_api_request_and_llm_config_normalise_the_provider(
    raw: str, expected: str
) -> None:
    assert LLMConfigRequest(provider=raw).provider == expected
    assert LLMConfig(provider=raw, model="m", api_key="k").provider == expected


def test_api_request_without_a_provider_stays_unset() -> None:
    assert LLMConfigRequest().provider is None
