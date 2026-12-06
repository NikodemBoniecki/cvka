"""The resume cap is exposed as a useful HTTP response across API routes."""

from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.routers import resumes


@pytest.mark.asyncio
async def test_duplicate_at_openrouter_limit_returns_429_and_quota_status(
    tmp_path, monkeypatch
) -> None:
    provider = "chatgpt"

    def config() -> SimpleNamespace:
        return SimpleNamespace(provider=provider)

    monkeypatch.setattr("app.services.resume_quota.get_llm_config", config)
    monkeypatch.setattr("app.database.get_llm_config", config)
    database = Database(db_path=tmp_path / "quota-api.db")
    monkeypatch.setattr(resumes, "db", database)
    try:
        source = await database.create_resume(
            "source CV", is_master=True, processing_status="ready"
        )
        provider = "openrouter"
        for i in range(3):
            await database.create_resume(f"OpenRouter CV {i}")

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                f"/api/v1/resumes/{source['resume_id']}/duplicate"
            )
            quota = await client.get("/api/v1/resumes/creation-quota")

        assert response.status_code == 429
        assert response.json()["code"] == "openrouter_resume_limit"
        assert quota.json() == {
            "provider": "openrouter",
            "enabled": True,
            "limit": 3,
            "used": 3,
            "remaining": 0,
        }
    finally:
        await database.close()
