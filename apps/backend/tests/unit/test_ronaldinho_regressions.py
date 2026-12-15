import copy

import pytest

from app.services.heavy_grounding import (
    _typed_requirement_interview,
    ronaldinho_writer_answers,
)
from app.services.heavy_plus_rewrite import _preserve_condensed_experience
from app.services.ronaldinho_audit import apply_ronaldinho_corrections


def test_option_answers_are_not_lost() -> None:
    answers = [
        {
            "id": "q1",
            "keyword": "Reporting tool",
            "answer_mode": "options",
            "fact_kind": "technical_skill",
            "level": "used",
            "context": "Built weekly reports",
        },
        {
            "id": "q2",
            "keyword": "Database",
            "answer_mode": "options",
            "fact_kind": "technical_skill",
            "level": "basic",
        },
        {
            "id": "q3",
            "keyword": "Platform",
            "answer_mode": "options",
            "fact_kind": "technical_skill",
            "level": "none",
        },
    ]
    result = ronaldinho_writer_answers({}, answers)
    assert [item.get("level") for item in result] == ["used", "basic", "none"]
    assert result[0]["context"] == "Built weekly reports"
    assert result[1]["context"] == ""


def test_history_restores_source_identity_and_missing_entries() -> None:
    source = {
        "workExperience": [
            {
                "id": 1,
                "title": "Analyst",
                "company": "A",
                "years": "2024",
                "condensed": False,
            },
            {
                "id": 2,
                "title": "Intern",
                "company": "B",
                "years": "2023",
                "condensed": True,
            },
        ]
    }
    generated = {
        "workExperience": [
            {
                "id": 1,
                "title": "Director",
                "company": "A",
                "years": "2020",
                "description": ["Prepared reports"],
            },
            {"id": 99, "title": "Invented", "company": "C", "years": "2022"},
        ]
    }
    original = copy.deepcopy(source)
    result = _preserve_condensed_experience(source, generated)["workExperience"]
    assert [(e["id"], e["title"], e["company"], e["years"]) for e in result] == [
        (1, "Analyst", "A", "2024"),
        (2, "Intern", "B", "2023"),
    ]
    assert result[0]["description"] == ["Prepared reports"]
    assert result[1]["condensed"] is True
    assert source == original


def test_fallback_prioritizes_work_requirements() -> None:
    categories = {
        "logistics_and_conditions": [
            "Travel",
            "Onsite",
            "Shifts",
            "Start date",
            "Location",
        ],
        "hard_skills_and_tools": ["Python", "SQL"],
    }
    result = _typed_requirement_interview(
        categories, "en", {}, {}, quick_actions=True, prefer_substantive=True
    )
    assert [q["keyword"] for q in result["questions"]][:2] == ["Python", "SQL"]


def test_audit_changes_only_flagged_text_and_keeps_source_identity() -> None:
    candidate = {
        "summary": "Analyst with 10 years of experience.",
        "workExperience": [
            {"id": 1, "title": "Analyst", "description": ["Prepared reports"]}
        ],
        "additional": {"technicalSkills": ["SQL", "Invented tool"]},
    }
    result = apply_ronaldinho_corrections(
        candidate,
        [
            {"path": ["summary"], "replacement": "Analyst with reporting experience."},
            {"path": ["additional", "technicalSkills", 1], "replacement": ""},
        ],
    )
    assert result["summary"] == "Analyst with reporting experience."
    assert result["workExperience"] == candidate["workExperience"]
    assert result["additional"]["technicalSkills"] == ["SQL"]
    assert candidate["summary"].startswith("Analyst with 10")


def test_audit_rejects_identity_changes_and_invalid_paths() -> None:
    candidate = {"workExperience": [{"id": 1, "title": "Analyst"}]}
    with pytest.raises(ValueError):
        apply_ronaldinho_corrections(
            candidate,
            [{"path": ["workExperience", 0, "title"], "replacement": "Director"}],
        )
    with pytest.raises(ValueError):
        apply_ronaldinho_corrections(
            candidate, [{"path": ["summary"], "replacement": "Invented"}]
        )


def test_custom_history_and_education_keep_source_identity() -> None:
    source = {
        "education": [
            {"id": 4, "institution": "University", "degree": "BA", "years": "2021"}
        ],
        "customSections": {
            "volunteer": {
                "sectionType": "itemList",
                "items": [
                    {
                        "id": 8,
                        "title": "Coordinator",
                        "years": "2022",
                        "description": ["Organized events"],
                    }
                ],
            }
        },
    }
    generated = {
        "education": [
            {"id": 4, "institution": "Other", "degree": "PhD", "years": "2018"}
        ],
        "customSections": {
            "volunteer": {
                "sectionType": "itemList",
                "items": [
                    {
                        "id": 8,
                        "title": "Director",
                        "description": ["Coordinated events"],
                    },
                    {"id": 9, "title": "Invented", "description": ["Something"]},
                ],
            }
        },
    }
    result = _preserve_condensed_experience(source, generated)
    assert result["education"] == source["education"]
    items = result["customSections"]["volunteer"]["items"]
    assert len(items) == 1
    assert items[0]["title"] == "Coordinator"
    assert items[0]["description"] == ["Coordinated events"]


def test_fallback_can_return_no_questions_when_requirements_are_present() -> None:
    source = {"summary": "Analyst working with SQL"}
    result = _typed_requirement_interview(
        {"hard_skills_and_tools": ["SQL"]},
        "en",
        {},
        source,
        quick_actions=True,
        prefer_substantive=True,
    )
    assert result["questions"] == []


async def test_audit_uses_evidence_and_applies_only_requested_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import ronaldinho_audit

    calls = []

    async def fake_complete_json(**kwargs: object) -> dict:
        calls.append(kwargs)
        return {
            "corrections": [{"path": ["summary"], "replacement": "Reporting analyst."}]
        }

    monkeypatch.setattr(ronaldinho_audit, "complete_json", fake_complete_json)
    source = {"summary": "Reporting analyst"}
    candidate = {"summary": "Senior reporting analyst", "workExperience": []}
    result = await ronaldinho_audit.audit_ronaldinho(source, candidate, [])
    assert result == {"summary": "Reporting analyst.", "workExperience": []}
    assert "SOURCE CV" in str(calls[0]["prompt"])
    assert calls[0]["operation_name"] == "ronaldinho_fact_check"


async def test_audit_rejects_malformed_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import ronaldinho_audit

    async def fake_complete_json(**kwargs: object) -> dict:
        return {"resume": {}}

    monkeypatch.setattr(ronaldinho_audit, "complete_json", fake_complete_json)
    with pytest.raises(ValueError):
        await ronaldinho_audit.audit_ronaldinho({}, {"summary": "CV"}, [])


def test_removing_description_keeps_styles_aligned() -> None:
    candidate = {
        "workExperience": [
            {
                "description": ["First", "Unsupported", "Third"],
                "descriptionStyles": ["bullet", "plain", "bullet"],
            }
        ]
    }
    result = apply_ronaldinho_corrections(
        candidate,
        [{"path": ["workExperience", 0, "description", 1], "replacement": ""}],
    )
    assert result["workExperience"][0]["description"] == ["First", "Third"]
    assert result["workExperience"][0]["descriptionStyles"] == ["bullet", "bullet"]


async def test_direct_writer_audits_only_ronaldinho(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.models import ResumeData
    from app.services import heavy_plus_rewrite

    source = ResumeData.model_validate(
        {
            "summary": "Reporting analyst",
            "workExperience": [
                {"id": 1, "title": "Analyst", "company": "A", "years": "2024"}
            ],
        }
    ).model_dump()
    generated = copy.deepcopy(source)
    generated["workExperience"][0]["title"] = "Director"
    audits = []

    async def fake_writer(**kwargs: object) -> dict:
        return copy.deepcopy(generated)

    async def fake_audit(source_cv: dict, candidate: dict, answers: list) -> dict:
        audits.append(copy.deepcopy(candidate))
        return candidate

    monkeypatch.setattr(heavy_plus_rewrite, "complete_json", fake_writer)
    monkeypatch.setattr(heavy_plus_rewrite, "audit_ronaldinho", fake_audit)
    result = await heavy_plus_rewrite.rewrite_ronaldinho(
        source, "Offer", {}, [], "en", None
    )
    assert result["workExperience"][0]["title"] == "Analyst"
    assert len(audits) == 1
    await heavy_plus_rewrite.rewrite_heavy_plus(source, "Offer", {}, [], "en", None)
    assert len(audits) == 1


async def test_confirmed_custom_language_survives_history_preservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.models import ResumeData
    from app.services import heavy_plus_rewrite

    source = ResumeData.model_validate(
        {
            "summary": "Customer support assistant",
            "customSections": {
                "preset:languages": {
                    "sectionType": "itemList",
                    "items": [{"id": 1, "title": "Polish"}],
                }
            },
        }
    ).model_dump()
    generated = copy.deepcopy(source)

    async def fake_writer(**kwargs: object) -> dict:
        return copy.deepcopy(generated)

    async def fake_audit(source_cv: dict, candidate: dict, answers: list) -> dict:
        return candidate

    monkeypatch.setattr(heavy_plus_rewrite, "complete_json", fake_writer)
    monkeypatch.setattr(heavy_plus_rewrite, "audit_ronaldinho", fake_audit)
    answers = [
        {
            "id": "q1",
            "answer_mode": "yes_no",
            "fact_kind": "language",
            "answer": "yes",
            "cv_label": "English",
        }
    ]
    result = await heavy_plus_rewrite.rewrite_ronaldinho(
        source, "Offer", {}, answers, "en", None
    )
    titles = [
        item["title"] for item in result["customSections"]["preset:languages"]["items"]
    ]
    assert titles == ["Polish", "English"]


def test_headline_can_change_without_changing_contact_identity() -> None:
    source = {
        "personalInfo": {"name": "Anna", "email": "anna@example.test", "title": ""}
    }
    generated = {
        "personalInfo": {
            "name": "Other",
            "email": "other@example.test",
            "title": "Analyst",
        }
    }
    result = _preserve_condensed_experience(source, generated)
    assert result["personalInfo"] == {
        "name": "Anna",
        "email": "anna@example.test",
        "title": "Analyst",
    }
    reviewed = apply_ronaldinho_corrections(
        result,
        [{"path": ["personalInfo", "title"], "replacement": "Reporting analyst"}],
    )
    assert reviewed["personalInfo"]["title"] == "Reporting analyst"
    with pytest.raises(ValueError):
        apply_ronaldinho_corrections(
            result,
            [{"path": ["personalInfo", "email"], "replacement": "other@example.test"}],
        )


def test_foreign_language_title_can_be_reviewed_without_editing_company() -> None:
    source = {
        "summary": "Specjalista ds. zakupów z doświadczeniem w porównywaniu ofert dostawców.",
        "workExperience": [
            {
                "id": 1,
                "title": "Specjalista ds. zakupów",
                "company": "A",
                "years": "2024",
            }
        ],
    }
    generated = {
        "workExperience": [
            {
                "id": 1,
                "title": "Procurement Specialist",
                "company": "Other",
                "years": "2020",
            }
        ]
    }
    result = _preserve_condensed_experience(source, generated, "en")
    assert result["workExperience"][0] == {
        "id": 1,
        "title": "Procurement Specialist",
        "company": "A",
        "years": "2024",
    }
    with pytest.raises(ValueError):
        apply_ronaldinho_corrections(
            result,
            [{"path": ["workExperience", 0, "title"], "replacement": "Director"}],
        )
    checked = apply_ronaldinho_corrections(
        result,
        [
            {
                "path": ["workExperience", 0, "title"],
                "replacement": "Procurement Specialist",
            }
        ],
        {0},
    )
    assert checked["workExperience"][0]["title"] == "Procurement Specialist"
