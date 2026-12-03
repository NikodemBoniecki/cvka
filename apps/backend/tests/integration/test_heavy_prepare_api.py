"""Heavy clarification is bound to the current source and offer."""

from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient

from app.main import app
from tests.integration.test_ai_preservation_api import _seed


async def test_prepare_returns_missing_skill_question_and_fingerprint(
    isolated_db: object, sample_resume: dict
) -> None:
    resume_id, job_id = await _seed(isolated_db, sample_resume)
    keywords = {
        "role": "IT Specialist (m/w/x)",
        "required_skills": ["SAP"],
        "preferred_skills": [],
    }
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch(
            "app.routers.resumes.analyze_heavy_offer",
            new_callable=AsyncMock,
            return_value={
                "clean_role_title": "IT Specialist",
                "clarifying_questions": [
                    {"id": "q1", "keyword": "SAP", "question": "Have you used SAP?"}
                ],
            },
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result["fingerprint"]) == 64
    assert any(question["keyword"] == "SAP" for question in result["questions"])
    assert all(len(question["id"]) > 0 for question in result["questions"])


async def test_heavy_preview_and_confirm_keep_natural_headline(
    isolated_db: object, sample_resume: dict
) -> None:
    import copy

    from app.schemas.models import ResumeData

    resume_id, job_id = await _seed(isolated_db, sample_resume)
    keywords = {
        "role": "IT Specialist (m/w/x)",
        "required_skills": ["SAP"],
        "preferred_skills": [],
        "keywords": [],
    }

    async def grounded(source: dict, *args: object, **kwargs: object) -> dict:
        result = copy.deepcopy(source)
        result["personalInfo"]["title"] = "Junior IT Specialist"
        keywords = args[1]
        assert isinstance(keywords, dict)
        keywords["clean_role_title"] = "Junior IT Specialist"
        keywords["semantic_bridges"] = []
        return result

    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch("app.routers.resumes.rewrite_heavy", side_effect=grounded),
        patch(
            "app.routers.resumes.generate_resume_title",
            new_callable=AsyncMock,
            return_value="Tailored resume",
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            preview = await client.post(
                "/api/v1/resumes/improve/preview",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            assert preview.status_code == 200, preview.text
            data = preview.json()["data"]
            assert (
                data["resume_preview"]["personalInfo"]["title"]
                == "Junior IT Specialist"
            )
            assert "SAP" in data["ats_score"]["missing_keywords"]
            from app.database import db

            stored_job = await db.get_job(job_id)
            assert stored_job["job_keywords"]["clean_role_title"] == (
                "Junior IT Specialist"
            )
            confirmed = await client.post(
                "/api/v1/resumes/improve/confirm",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "preview_id": data["preview_id"],
                    "improved_data": ResumeData.model_validate(
                        data["resume_preview"]
                    ).model_dump(),
                    "improvements": data["improvements"],
                },
            )
            assert confirmed.status_code == 200, confirmed.text
            assert (
                confirmed.json()["data"]["resume_preview"]["personalInfo"]["title"]
                == "Junior IT Specialist"
            )


async def test_direct_heavy_saves_the_plan_used_for_its_ats_score(
    isolated_db: object, sample_resume: dict
) -> None:
    import copy

    from app.database import db

    resume_id, job_id = await _seed(isolated_db, sample_resume)
    keywords = {
        "role": "IT Specialist (m/w/x)",
        "keywords": ["Team coordination"],
        "required_skills": [],
        "preferred_skills": [],
    }

    async def grounded(source: dict, *args: object, **kwargs: object) -> dict:
        result = copy.deepcopy(source)
        result["personalInfo"]["title"] = "IT Specialist"
        result["summary"] = "Team coordination in technical support."
        job_terms = args[1]
        assert isinstance(job_terms, dict)
        job_terms["clean_role_title"] = "IT Specialist"
        job_terms["semantic_bridges"] = []
        return result

    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch("app.routers.resumes.rewrite_heavy", side_effect=grounded),
        patch(
            "app.routers.resumes.generate_resume_title",
            new_callable=AsyncMock,
            return_value="Tailored resume",
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/resumes/improve",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
    assert response.status_code == 200, response.text
    stored_job = await db.get_job(job_id)
    assert stored_job["job_keywords"]["clean_role_title"] == "IT Specialist"
    assert response.json()["data"]["ats_score"]["sub_scores"]["title_match"] == 100
