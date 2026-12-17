"""OpenRouter resume creation quota is transactional and account scoped."""

import asyncio
from types import SimpleNamespace

import pytest

from app.database import Database
from app.services.resume_quota import ResumeCreationLimitError
from app.tenancy import reset_tenant_id, set_tenant_id


@pytest.fixture
def openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    def config() -> SimpleNamespace:
        return SimpleNamespace(provider="openrouter")

    monkeypatch.setattr("app.services.resume_quota.get_llm_config", config)
    monkeypatch.setattr("app.database.get_llm_config", config)


@pytest.mark.asyncio
async def test_quota_is_shared_across_resume_creation_paths_and_survives_delete(
    tmp_path, openrouter
) -> None:
    database = Database(db_path=tmp_path / "quota.db")
    try:
        original = await database.create_resume("source", is_master=True)
        await database.create_resume_atomic_master(
            "second master", processing_status="ready"
        )
        job = await database.create_job("job description", original["resume_id"])
        await database.create_tailored_resume(
            request_id="tailor-request",
            original_resume_id=original["resume_id"],
            job_id=job["job_id"],
            resume_fields={"content": "tailored", "processing_status": "ready"},
            improvements=[],
        )
        for i in range(7):
            await database.create_resume(f"additional resume {i}")

        quota = await database.get_resume_creation_quota()
        assert quota == {
            "provider": "openrouter",
            "enabled": True,
            "limit": 40,
            "used": 10,
            "remaining": 30,
        }
        await database.delete_resume(original["resume_id"])
        with pytest.raises(ResumeCreationLimitError):
            await database.create_resume("fourth")
        assert (await database.get_resume_creation_quota())["used"] == 10
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_quota_is_isolated_by_account(tmp_path, openrouter) -> None:
    database = Database(db_path=tmp_path / "quota-tenants.db")
    try:
        token_a = set_tenant_id("account-a")
        for i in range(40):
            await database.create_resume(f"A resume {i}")
        reset_tenant_id(token_a)

        token_b = set_tenant_id("account-b")
        assert (await database.get_resume_creation_quota())["used"] == 0
        await database.create_resume("B resume")
        reset_tenant_id(token_b)

        token_a = set_tenant_id("account-a")
        assert (await database.get_resume_creation_quota())["remaining"] == 0
        with pytest.raises(ResumeCreationLimitError):
            await database.create_resume("A fourth resume")
        reset_tenant_id(token_a)
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_chatgpt_provider_has_no_quota_and_does_not_consume_openrouter_usage(
    tmp_path, monkeypatch
) -> None:
    provider = "chatgpt"

    def config() -> SimpleNamespace:
        return SimpleNamespace(provider=provider)

    monkeypatch.setattr("app.services.resume_quota.get_llm_config", config)
    monkeypatch.setattr("app.database.get_llm_config", config)
    database = Database(db_path=tmp_path / "chatgpt-quota.db")
    try:
        for i in range(5):
            await database.create_resume(f"ChatGPT resume {i}")
        assert await database.get_resume_creation_quota() == {
            "provider": "chatgpt",
            "enabled": False,
            "limit": None,
            "used": 0,
            "remaining": None,
        }
        provider = "openrouter"
        await database.create_resume("first OpenRouter resume")
        assert (await database.get_resume_creation_quota())["used"] == 1
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_concurrent_creations_cannot_exceed_forty(tmp_path, openrouter) -> None:
    database = Database(db_path=tmp_path / "quota-race.db")
    try:
        outcomes = await asyncio.gather(
            *(database.create_resume(f"resume {i}") for i in range(41)),
            return_exceptions=True,
        )
        assert sum(not isinstance(item, Exception) for item in outcomes) == 40
        assert sum(isinstance(item, ResumeCreationLimitError) for item in outcomes) == 1
        assert (await database.get_resume_creation_quota())["used"] == 40
    finally:
        await database.close()
