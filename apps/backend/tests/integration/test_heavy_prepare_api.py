"""Heavy clarification is bound to the current source and offer."""

from unittest.mock import AsyncMock, patch

import pytest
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
    alignment_model_call = AsyncMock(return_value={})
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch("app.services.heavy_grounding.complete_json", alignment_model_call),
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
    alignment_model_call.assert_awaited_once()


async def test_keywords_mode_asks_three_questions_without_heavy_planning(
    isolated_db: object, sample_resume: dict
) -> None:
    resume_id, job_id = await _seed(isolated_db, sample_resume)
    keywords = {
        "required_skills": ["SAP", "Jira", "SQL"],
        "preferred_skills": [],
        "keywords": [],
    }
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "prompt_id": "keywords",
                },
            )

    assert response.status_code == 200, response.text
    assert len(response.json()["questions"]) >= 3
    assert {row["keyword"] for row in response.json()["questions"]} >= {
        "SAP",
        "Jira",
        "SQL",
    }
    assert response.json()["ats_plan"] is None


async def test_prepare_endpoints_return_all_missing_requirements(
    isolated_db: object, sample_resume: dict
) -> None:
    resume_id, job_id = await _seed(isolated_db, sample_resume)
    requirements = [f"Tool {index}" for index in range(1, 8)]
    keywords = {
        "required_skills": requirements,
        "preferred_skills": [],
        "requirement_categories": {
            "hard_skills_and_tools": requirements,
            "responsibilities_and_processes": [],
            "behavioral_traits": [],
            "logistics_and_conditions": [],
        },
    }
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            side_effect=[
                {},
                {
                    "company_profile": [],
                    "company_culture_and_tone": [],
                    "company_relevant_challenges": [],
                    "company_sources": [],
                },
                {},
            ],
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            prepared = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            queued = await client.post(
                "/api/v1/resumes/improve/heavy/prepare-text",
                json={
                    "resume_id": resume_id,
                    "job_description": "Engineer needs seven tools",
                },
            )
    assert prepared.status_code == 200, prepared.text
    assert queued.status_code == 200, queued.text
    for response in (prepared, queued):
        assert [row["keyword"] for row in response.json()["questions"]] == requirements[
            :5
        ]
        assert response.json()["questions"][-1]["id"] == "q5"


async def test_prepare_text_returns_queue_questions_without_saving_a_job(
    isolated_db: object, sample_resume: dict
) -> None:
    resume_id, _ = await _seed(isolated_db, sample_resume)
    description = "IT Specialist at Example: SAP and Python"
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value={"required_skills": ["SAP"], "preferred_skills": []},
        ),
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            side_effect=[
                {
                    "company_profile": [],
                    "company_culture_and_tone": [],
                    "company_relevant_challenges": [],
                    "company_sources": [],
                },
                {"analysis": {}, "questions": []},
            ],
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/resumes/improve/heavy/prepare-text",
                json={"resume_id": resume_id, "job_description": description},
            )
    assert response.status_code == 200, response.text
    assert response.json()["questions"][0]["keyword"] == "SAP"
    assert len(response.json()["fingerprint"]) == 64


async def test_heavy_interview_falls_back_to_typed_atomic_questions(
    isolated_db: object, sample_resume: dict
) -> None:
    resume_id, _ = await _seed(isolated_db, sample_resume)
    categories = {
        "hard_skills_and_tools": ["Prawo jazdy kat. B", "systemy diagnostyczne"],
        "responsibilities_and_processes": ["wdrażanie systemów klinicznych"],
        "behavioral_traits": ["współpraca z klientem"],
        "logistics_and_conditions": ["częste podróże do klientów"],
    }
    keywords = {
        "required_skills": ["Prawo jazdy kat. B", "systemy diagnostyczne"],
        "preferred_skills": [],
        "requirement_categories": categories,
        "target_language": "pl",
    }
    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            return_value={
                "analysis": {
                    key: []
                    for key in (
                        "hard_must_have",
                        "hard_nice_to_have",
                        "soft_skills",
                        "responsibilities_and_business_goal",
                        "ats_keywords",
                        "company_profile",
                        "company_culture_and_tone",
                        "company_relevant_challenges",
                        "resume_strengths",
                        "generic_or_weak_copy",
                        "irrelevant_or_outdated_content",
                        "overlap_points",
                        "gaps",
                        "company_sources",
                    )
                },
                "questions": [
                    {
                        "keyword": "prawo jazdy kat. B",
                        "question": "Które z tych czynności wykonywałeś/aś?",
                        "answer_mode": "activities",
                        "fact_kind": "experience",
                        "evidence_scope": "cv_entry",
                        "activities": ["prowadzenie samochodu", "dojazd do klienta"],
                    }
                ],
            },
        ),
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/resumes/improve/heavy/prepare-text",
                json={
                    "resume_id": resume_id,
                    "job_description": "Konsultant wdraża systemy diagnostyczne. Wymagane prawo jazdy kat. B i częste podróże do klientów.",
                    "prompt_id": "heavy",
                },
            )

    assert response.status_code == 200, response.text
    questions = response.json()["questions"]
    assert all(question["answer_mode"] != "activities" for question in questions)
    assert any(
        question["fact_kind"] == "credential"
        and question["answer_mode"] == "yes_no"
        and "prawo jazdy" in question["keyword"].casefold()
        for question in questions
    )
    assert any(
        question["fact_kind"] == "logistics" and question["answer_mode"] == "yes_no"
        for question in questions
    )
    assert any(
        question["fact_kind"] == "technical_skill"
        and question["answer_mode"] == "options"
        for question in questions
    )


@pytest.mark.parametrize(
    ("level", "expected_label"),
    [("used", "SAP"), ("basic", "SAP (")],
)
async def test_confirmed_skill_is_saved_and_not_asked_again(
    isolated_db: object, sample_resume: dict, level: str, expected_label: str
) -> None:
    import copy

    from app.database import db
    from app.schemas.models import ResumeData

    resume_id, job_id = await _seed(isolated_db, sample_resume)
    await db.update_job(job_id, {"content": "IT Specialist at Example: SAP"})
    keywords = {
        "role": "IT Specialist",
        "required_skills": ["SAP", "Jira", "Ansible", "ServiceNow"],
        "preferred_skills": [],
    }

    async def grounded(source: dict, *args: object, **kwargs: object) -> dict:
        result = copy.deepcopy(source)
        result["personalInfo"]["title"] = "IT Specialist"
        return result

    with (
        patch(
            "app.routers.resumes.extract_job_keywords",
            new_callable=AsyncMock,
            return_value=keywords,
        ),
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            return_value={},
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
            prepare = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            assert prepare.status_code == 200, prepare.text
            assert len(prepare.json()["questions"]) == 3
            preview = await client.post(
                "/api/v1/resumes/improve/preview",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "prompt_id": "heavy",
                    "progress_id": prepare.json()["match_operation_id"],
                    "heavy_plus_analysis": prepare.json()["analysis"],
                    "heavy_source_fingerprint": prepare.json()["fingerprint"],
                    "heavy_answers": [
                        {
                            "id": question["id"],
                            "keyword": question["keyword"],
                            "level": level if question["keyword"] == "SAP" else "none",
                            "context": "",
                            "answer": "Answered clarification.",
                        }
                        for question in prepare.json()["questions"]
                    ],
                },
            )
            assert preview.status_code == 200, preview.text
            data = preview.json()["data"]
            stored_preview = await db.get_preview(data["preview_id"])
            assert stored_preview is not None
            assert stored_preview["source_data"]["additional"]["technicalSkills"]
            assert any(
                str(skill).startswith(expected_label)
                for skill in stored_preview["source_data"]["additional"][
                    "technicalSkills"
                ]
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
            assert (await db.get_resume(resume_id))["confirmed_skills"] == [
                {"keyword": "SAP", "level": level, "context": ""}
            ]
            again = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            assert again.status_code == 200, again.text
            assert len(again.json()["questions"]) == 2
            assert "SAP" not in {row["keyword"] for row in again.json()["questions"]}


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
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            return_value={},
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
            prepare = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            assert prepare.status_code == 200, prepare.text
            preview = await client.post(
                "/api/v1/resumes/improve/preview",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "prompt_id": "heavy",
                    "progress_id": prepare.json()["match_operation_id"],
                    "heavy_plus_analysis": prepare.json()["analysis"],
                    "heavy_source_fingerprint": prepare.json()["fingerprint"],
                    "heavy_answers": [],
                },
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
            from app.database import db
            from app.services.billing import entitlement_snapshot

            assert (await entitlement_snapshot(db, "local"))[
                "trial_matches_remaining"
            ] == 2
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
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            return_value={},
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
            prepare = await client.post(
                "/api/v1/resumes/improve/heavy/prepare",
                json={"resume_id": resume_id, "job_id": job_id, "prompt_id": "heavy"},
            )
            assert prepare.status_code == 200, prepare.text
            response = await client.post(
                "/api/v1/resumes/improve",
                json={
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "prompt_id": "heavy",
                },
            )
    assert response.status_code == 200, response.text
    stored_job = await db.get_job(job_id)
    assert stored_job["job_keywords"]["clean_role_title"] == "IT Specialist"
    assert response.json()["data"]["ats_score"]["sub_scores"]["title_match"] == 100
