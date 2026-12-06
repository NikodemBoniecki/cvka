"""Heavy tailoring keeps source facts even when the offer asks for more."""

import copy
from unittest.mock import AsyncMock, patch

import pytest

from app.services.heavy_grounding import (
    audit_heavy,
    clarification_questions,
    clean_headline,
    confirmed_answers,
    deterministic_audit,
    fact_base,
    missing_heavy_questions,
    source_fingerprint,
    source_with_confirmed_skills,
    validate_heavy_resume,
)
from app.services.pdf_metadata import prepare_pdf_resume
from app.services.resume_preservation import finalize_ai_resume


@pytest.mark.asyncio
@pytest.mark.parametrize("role_title", ["", None, 42])
async def test_offer_plan_allows_an_offer_without_a_role_title(
    role_title: object,
) -> None:
    from app.services.heavy_grounding import analyze_heavy_offer

    plan = {
        "clean_role_title": role_title,
        "verifiable_requirements": [],
        "conceptual_and_transferable": [],
        "semantic_bridges": [],
        "professional_skill_terms": [],
        "skills_to_drop": [],
        "clarifying_questions": [],
        "entry_budgets": [],
    }
    with patch(
        "app.services.heavy_grounding.complete_json",
        new_callable=AsyncMock,
        return_value=plan,
    ):
        result = await analyze_heavy_offer(_source(), "Requirements: SQL", "en")

    assert result["clean_role_title"] == ""


def _source() -> dict:
    return {
        "personalInfo": {"name": "Candidate", "title": "IT student"},
        "summary": "Looking for a first IT job after a short PC repair internship.",
        "workExperience": [
            {
                "id": 1,
                "title": "Intern",
                "company": "PC CLINIC",
                "years": "2025",
                "description": ["Installed systems and drivers."],
            }
        ],
        "personalProjects": [
            {
                "id": 2,
                "name": "Syberis",
                "description": [
                    "Website for a dog breeder built in Next.js and React."
                ],
            }
        ],
        "additional": {"technicalSkills": ["Next.js", "React"]},
    }


def test_basic_familiarity_does_not_authorize_role_use_or_unqualified_skill() -> None:
    source = _source()
    source["additional"]["technicalSkills"].append("Jira (basic)")
    candidate = copy.deepcopy(source)
    candidate["workExperience"][0]["description"] = [
        "Installed systems and drivers with Jira."
    ]
    candidate["additional"]["technicalSkills"] = ["Jira"]
    checked, issues = deterministic_audit(
        source,
        candidate,
        [],
        "IT Specialist",
        {"verifiable_requirements": ["Jira"], "clean_role_title": "IT Specialist"},
    )
    assert "Jira" not in " ".join(checked["workExperience"][0]["description"])
    assert checked["additional"]["technicalSkills"] == ["Jira (basic)"]
    assert any("Jira" in issue for issue in issues)


def test_thin_cv_questions_do_not_promote_offer_to_fact() -> None:
    source = _source()
    facts = fact_base(source)
    assert facts["thin_cv"] is True
    assert (
        "Website for a dog breeder"
        in facts["entries"]["personalProjects"][0]["verified_tasks"][0]
    )
    questions = clarification_questions(source, {"required_skills": ["SAP", "Jira"]})
    assert len(questions) == 4
    assert questions[0]["keyword"] == "SAP"
    assert "SAP" not in str(facts)
    assert source_fingerprint(source, "offer") != source_fingerprint(
        source, "changed offer"
    )


def test_missing_questions_cover_every_hard_requirement_for_any_offer() -> None:
    source = _source()
    requirements = [
        "React",
        "Tool A",
        "Tool B",
        "Tool C",
        "Tool D",
        "Tool E",
        "Tool F",
        "Tool G",
    ]
    keywords = {
        "required_skills": requirements,
        "preferred_skills": ["Tool H"],
        "requirement_categories": {
            "hard_skills_and_tools": [*requirements, "Hard Only", "tool a"],
            "responsibilities_and_processes": ["Coordinate projects"],
            "behavioral_traits": ["Independent"],
            "logistics_and_conditions": ["Weekend shifts"],
        },
    }
    questions = missing_heavy_questions(source, keywords)
    assert [question["keyword"] for question in questions] == requirements[1:] + [
        "Tool H",
        "Hard Only",
    ]
    assert [question["id"] for question in questions] == [f"q{i}" for i in range(1, 10)]
    confirmed_source = source_with_confirmed_skills(
        source, [{"keyword": "Tool F", "level": "used", "context": ""}]
    )
    assert "Tool F" not in [
        question["keyword"]
        for question in missing_heavy_questions(confirmed_source, keywords)
    ]


def test_offer_questions_include_three_skills_and_prioritize_missing_ones() -> None:
    source = _source()
    questions = missing_heavy_questions(
        source,
        {
            "required_skills": ["React", "SAP", "SQL"],
            "preferred_skills": [],
        },
        "pl",
    )

    assert len(questions) == 3
    assert [question["keyword"] for question in questions] == ["SAP", "SQL", "React"]
    assert "praktyczne doświadczenie" in questions[0]["question"]
    assert "widnieje React" in questions[2]["question"]


def test_offer_questions_never_exceed_ten() -> None:
    questions = missing_heavy_questions(
        _source(),
        {
            "required_skills": [f"Tool {index}" for index in range(1, 16)],
            "preferred_skills": [],
        },
    )

    assert len(questions) == 10
    assert [question["id"] for question in questions] == [f"q{i}" for i in range(1, 11)]


def test_audit_restores_unsupported_tool_in_its_entry() -> None:
    source = _source()
    candidate = _source()
    candidate["workExperience"][0]["description"] = [
        "Managed SAP and SLA at PC CLINIC."
    ]
    candidate["additional"]["technicalSkills"] = [
        "SAP",
        "Available in Szczecin",
        "React",
    ]
    candidate["personalInfo"]["title"] = "IT FINANCE SPECIALIST (M/W/X*)"
    checked, issues = deterministic_audit(
        source,
        candidate,
        [],
        "IT Finance Specialist",
        {"verifiable_requirements": ["SAP", "SLA"], "semantic_bridges": []},
    )
    assert checked["workExperience"][0]["description"] == [
        "Installed systems and drivers."
    ]
    assert "SAP" not in checked["additional"]["technicalSkills"]
    assert "Szczecin" not in str(checked["additional"]["technicalSkills"])
    assert checked["personalInfo"]["title"] == "IT Finance Specialist"
    assert issues


def test_headline_and_pdf_metadata_are_cleaned_without_guessing_links() -> None:
    assert (
        clean_headline("Junior IT (m/w/x*)", "IT student", "Senior IT") == "Junior IT"
    )
    source = _source()
    source["personalInfo"].update(
        {"title": "IT Student (k/m/x)", "github": "github.com21Studios"}
    )
    clean, issues = prepare_pdf_resume(source)
    assert clean["personalInfo"]["title"] == "IT Student"
    assert issues == ["github"]
    assert source["personalInfo"]["title"] == "IT Student (k/m/x)"


def test_negative_or_vague_answers_do_not_authorize_tools() -> None:
    answers = [
        {"id": "skill_0", "keyword": "SAP", "answer": "No, I have never used SAP"},
        {"id": "skill_1", "keyword": "Jira", "answer": "Yes"},
        {
            "id": "skill_2",
            "keyword": "Docker",
            "answer": "Used Docker in a university project",
        },
    ]
    assert [a["keyword"] for a in confirmed_answers(answers)] == ["Docker"]
    source = _source()
    candidate = _source()
    candidate["workExperience"][0]["description"] = ["Used SAP at PC CLINIC"]
    checked, _ = deterministic_audit(
        source,
        candidate,
        answers,
        "IT Support",
        {"verifiable_requirements": ["SAP"], "semantic_bridges": []},
    )
    assert "SAP" not in str(checked["workExperience"])


def test_planner_approval_cannot_turn_negative_or_hypothetical_into_fact() -> None:
    answers = [
        {
            "id": "q1",
            "keyword": "Docker",
            "answer": "No, I never used Docker",
            "_plan_verified": "true",
        },
        {
            "id": "q2",
            "keyword": "SAP",
            "answer": "I will learn SAP soon",
            "_plan_verified": "true",
        },
        {
            "id": "q3",
            "keyword": "PostgreSQL",
            "answer": "Used PostgreSQL",
            "_plan_verified": "true",
        },
    ]
    assert [answer["id"] for answer in confirmed_answers(answers)] == ["q3"]


async def test_independent_critic_output_still_passes_code_checks(
    sample_resume: dict, monkeypatch
) -> None:
    import copy
    from unittest.mock import AsyncMock

    from app.schemas.models import ResumeData
    from app.services import heavy_grounding

    source = ResumeData.model_validate(sample_resume).model_dump()
    forged = copy.deepcopy(source)
    forged["workExperience"][0]["description"][0] = "Managed SAP incidents"
    forged["additional"]["technicalSkills"].append("SAP")
    monkeypatch.setattr(
        heavy_grounding,
        "complete_json",
        AsyncMock(return_value={"resume": forged, "violations": []}),
    )
    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    checked, violations = await heavy_grounding.audit_heavy(
        source,
        forged,
        [],
        {
            "clean_role_title": "IT Support",
            "verifiable_requirements": ["SAP"],
            "semantic_bridges": [],
        },
    )
    assert (
        checked["workExperience"][0]["description"][0]
        == source["workExperience"][0]["description"][0]
    )
    assert "SAP" not in checked["additional"]["technicalSkills"]
    assert violations


async def test_empty_critic_violations_preserve_generated_json(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    import copy
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    candidate = copy.deepcopy(sample_resume)
    candidate["workExperience"][0]["description"][0] = (
        "Delivered documented Python services for customer requests."
    )
    critic_version = copy.deepcopy(candidate)
    critic_version["workExperience"][0]["description"][0] = "Shortened service work."
    monkeypatch.setattr(
        heavy_grounding,
        "complete_json",
        AsyncMock(return_value={"resume": critic_version, "violations": []}),
    )
    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    checked, violations = await heavy_grounding.audit_heavy(
        sample_resume, candidate, [], {"clean_role_title": "Senior Backend Engineer"}
    )
    assert checked == candidate
    assert violations == []


def test_deterministic_audit_restores_immutable_entry_anchors(
    sample_resume: dict,
) -> None:
    import copy

    from app.services.heavy_grounding import deterministic_audit

    candidate = copy.deepcopy(sample_resume)
    candidate["workExperience"][0]["company"] = "Invented Corp"
    candidate["workExperience"][0]["years"] = "2040 - 2042"
    candidate["workExperience"][0]["description"][0] += " by 999%"
    checked, issues = deterministic_audit(
        sample_resume, candidate, [], "Senior Backend Engineer"
    )
    assert (
        checked["workExperience"][0]["company"]
        == sample_resume["workExperience"][0]["company"]
    )
    assert (
        checked["workExperience"][0]["years"]
        == sample_resume["workExperience"][0]["years"]
    )
    assert "999%" not in checked["workExperience"][0]["description"][0]
    assert len(issues) >= 3


def test_deterministic_audit_normalizes_null_sections_and_keeps_styles_aligned() -> (
    None
):
    source = _source()
    candidate = copy.deepcopy(source)
    candidate["workExperience"][0]["description"] = ["Processed 999 orders", ""]
    candidate["workExperience"][0]["descriptionStyles"] = ["plain", "bullet"]
    candidate["additional"] = None
    candidate["customSections"] = None

    checked, issues = deterministic_audit(
        source, candidate, [], "", {"verifiable_requirements": []}
    )

    entry = checked["workExperience"][0]
    assert entry["description"] == source["workExperience"][0]["description"]
    assert len(entry["descriptionStyles"]) == len(entry["description"])
    assert (
        checked["additional"]["technicalSkills"]
        == source["additional"]["technicalSkills"]
    )
    assert checked["customSections"] == {}
    assert issues


def test_deterministic_audit_accepts_null_description_without_crashing() -> None:
    source = _source()
    candidate = copy.deepcopy(source)
    candidate["workExperience"][0]["description"] = None
    candidate["workExperience"][0]["descriptionStyles"] = None

    checked, issues = deterministic_audit(
        source, candidate, [], "", {"verifiable_requirements": []}
    )

    assert checked["workExperience"][0]["description"] == []
    assert checked["workExperience"][0]["descriptionStyles"] == []
    assert issues


@pytest.mark.asyncio
async def test_empty_critic_violations_return_cleaned_headline_and_dashes() -> None:
    source = _source()
    candidate = copy.deepcopy(source)
    candidate["personalInfo"]["title"] = "Cloud Engineer (m/f/d)"
    candidate["workExperience"][0]["description"] = [
        "Handled service work — documented the result."
    ]
    with (
        patch(
            "app.services.heavy_grounding.complete_json",
            new_callable=AsyncMock,
            return_value={"violations": []},
        ),
        patch("app.services.heavy_grounding.get_llm_config", return_value=None),
        patch("app.services.heavy_grounding.get_model_name", return_value="test"),
        patch("app.services.heavy_grounding.get_safe_max_tokens", return_value=8192),
    ):
        checked, issues = await audit_heavy(
            source,
            candidate,
            [],
            {"clean_role_title": "Cloud Engineer", "verifiable_requirements": []},
        )

    assert checked["personalInfo"]["title"] == "Cloud Engineer"
    assert "—" not in checked["workExperience"][0]["description"][0]
    assert issues


async def test_critic_approved_synthesis_and_em_dash_cleanup(
    sample_resume: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from app.schemas.models import ResumeData
    from app.services import heavy_grounding

    source = ResumeData.model_validate(sample_resume).model_dump()
    source["workExperience"][0]["description"] = [
        "Coordinated customer team and documented project delivery."
    ]
    source["additional"]["technicalSkills"].append("Git")
    draft = copy.deepcopy(source)
    draft["workExperience"][0]["description"] = [
        "Coordinated customer team — documented project delivery."
    ]
    draft["additional"]["technicalSkills"].append("Team coordination")
    monkeypatch.setattr(
        heavy_grounding,
        "complete_json",
        AsyncMock(
            return_value={
                "resume": draft,
                "violations": ["Removed an unrelated unsupported claim"],
            }
        ),
    )
    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    checked, violations = await heavy_grounding.audit_heavy(
        source,
        draft,
        [],
        {"clean_role_title": "Project Manager", "skills_to_drop": ["Git"]},
    )
    assert "Team coordination" in checked["additional"]["technicalSkills"]
    assert "Git" in checked["additional"]["technicalSkills"]
    assert "—" not in checked["workExperience"][0]["description"][0]
    assert violations == [
        "Removed an unrelated unsupported claim",
        "personalInfo.title: normalized headline",
        "workExperience[1].description[0]: normalized dash punctuation",
    ]


def test_answer_about_studies_cannot_be_assigned_to_service_job() -> None:
    source = _source()
    candidate = _source()
    candidate["workExperience"][0]["description"] = ["Used SAP at PC CLINIC"]
    answer = [
        {
            "id": "skill_0",
            "keyword": "SAP",
            "answer": "Used SAP in a university project",
        }
    ]
    checked, _ = deterministic_audit(
        source,
        candidate,
        answer,
        "IT Support",
        {"verifiable_requirements": ["SAP"], "semantic_bridges": []},
    )
    assert checked["workExperience"][0]["description"] == [
        "Installed systems and drivers."
    ]


def test_confirmed_q_answer_and_global_skill_preserve_grounded_rewrite() -> None:
    source = _source()
    source["workExperience"][0]["description"] = ["Deployed the application."]
    source["additional"]["technicalSkills"].append("Docker")
    candidate = _source()
    candidate["workExperience"][0]["description"] = [
        "Deployed the application with Docker and PostgreSQL at PC CLINIC."
    ]
    answer = [
        {
            "id": "q1",
            "keyword": "PostgreSQL",
            "answer": "Used PostgreSQL to deploy the application at PC CLINIC",
            "_plan_verified": "true",
        }
    ]
    checked, issues = deterministic_audit(
        source,
        candidate,
        answer,
        "IT Support",
        {"verifiable_requirements": ["Docker", "PostgreSQL"]},
    )
    assert (
        checked["workExperience"][0]["description"]
        == candidate["workExperience"][0]["description"]
    )
    assert issues == ["personalInfo.title: normalized headline"]


def test_custom_item_experience_is_in_fact_base_and_audited() -> None:
    source = _source()
    source["customSections"] = {
        "projects": {
            "sectionType": "itemList",
            "items": [
                {"id": 5, "title": "Lab", "description": ["Built an inventory app."]}
            ],
        }
    }
    facts = fact_base(source)
    assert facts["entries"]["customSections.projects"][0]["verified_tasks"] == [
        "Built an inventory app."
    ]
    candidate = copy.deepcopy(source)
    candidate["customSections"]["projects"]["items"][0]["description"] = [
        "Built an inventory app with SAP."
    ]
    checked, issues = deterministic_audit(
        source, candidate, [], "Developer", {"verifiable_requirements": ["SAP"]}
    )
    assert "SAP" not in str(checked["customSections"])
    assert issues


def test_heavy_preservation_keeps_decomposed_custom_item_bullets() -> None:
    source = _source()
    source["customSections"] = {
        "projects": {
            "sectionType": "itemList",
            "items": [
                {
                    "id": 5,
                    "title": "Lab",
                    "description": ["Built an inventory app and its interface."],
                }
            ],
        }
    }
    candidate = copy.deepcopy(source)
    candidate["customSections"]["projects"]["items"][0]["description"] = [
        "Built an inventory app.",
        "Built the inventory interface for the app.",
    ]
    result = finalize_ai_resume(
        source, candidate, allow_appended_rows=True, allow_restructured_rows=True
    )
    assert len(result["customSections"]["projects"]["items"][0]["description"]) == 2


def test_heavy_repairs_custom_sections_list_from_model(sample_resume: dict) -> None:
    from app.schemas.models import ResumeData

    candidate = ResumeData.model_validate(sample_resume).model_dump()
    candidate["customSections"] = {
        "projects": {
            "sectionType": "itemList",
            "items": [
                {"id": 5, "title": "Lab", "description": ["Built an inventory app."]}
            ],
        }
    }
    raw = copy.deepcopy(candidate)
    raw["customSections"] = []
    checked = validate_heavy_resume(raw, candidate)
    assert checked["customSections"]["projects"]["items"][0]["description"] == [
        "Built an inventory app."
    ]


def test_audit_keeps_short_skill_supported_by_a_longer_bridge() -> None:
    source = _source()
    source["workExperience"][0]["description"] = [
        "Coordinated team delivery during the internship."
    ]
    candidate = _source()
    candidate["additional"]["technicalSkills"] = ["Team coordination", "SAP"]
    checked, issues = deterministic_audit(
        source,
        candidate,
        [],
        "IT Support",
        {
            "verifiable_requirements": ["SAP"],
            "semantic_bridges": [
                {
                    "offer_phrase": "Team delivery coordination",
                    "verified_cv_evidence": "Coordinated team delivery during the internship.",
                }
            ],
        },
    )
    assert checked["additional"]["technicalSkills"] == ["Team coordination"]
    assert any("SAP" in issue for issue in issues)


def test_critic_approved_short_syntheses_survive_with_source_word_evidence() -> None:
    source = _source()
    source["workExperience"][0]["description"] = [
        "Koordynowałem zespół i komunikowałem się z klientami przy projekcie.",
        "Prowadziłem dokumentację projektu.",
    ]
    candidate = copy.deepcopy(source)
    candidate["additional"]["technicalSkills"] += [
        "koordynacja zespołów",
        "komunikacja z klientem",
        "dokumentacja projektowa",
        "Microsoft Office",
    ]
    checked, issues = deterministic_audit(
        source,
        candidate,
        [],
        "Project Manager",
        {"verifiable_requirements": ["Microsoft Office"]},
        critic_approved_skills={
            "koordynacja zespołów",
            "komunikacja z klientem",
            "dokumentacja projektowa",
            "Microsoft Office",
        },
    )
    assert {
        "koordynacja zespołów",
        "komunikacja z klientem",
        "dokumentacja projektowa",
    } <= set(checked["additional"]["technicalSkills"])
    assert "Microsoft Office" not in checked["additional"]["technicalSkills"]
    assert any("Microsoft Office" in issue for issue in issues)


def test_critic_vetted_transferable_skill_does_not_need_literal_source_words() -> None:
    source = _source()
    source["workExperience"][0]["description"] = [
        "Resolved customer objections during the sales process."
    ]
    candidate = copy.deepcopy(source)
    candidate["additional"]["technicalSkills"].append("Problem solving")
    checked, issues = deterministic_audit(
        source,
        candidate,
        [],
        "Sales Coordinator",
        {"conceptual_and_transferable": ["Problem solving"]},
        critic_approved_skills={"Problem solving"},
    )
    assert "Problem solving" in checked["additional"]["technicalSkills"]
    assert issues == ["personalInfo.title: normalized headline"]


async def test_offer_plan_keeps_only_bridges_with_literal_cv_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    monkeypatch.setattr(
        heavy_grounding,
        "complete_json",
        AsyncMock(
            return_value={
                "target_language": "de",
                "clean_role_title": "Projektleiter",
                "verifiable_requirements": ["SAP"],
                "conceptual_and_transferable": ["Koordination"],
                "semantic_bridges": [
                    {
                        "offer_phrase": "Koordination",
                        "verified_cv_evidence": "Installed systems and drivers.",
                    },
                    {
                        "offer_phrase": "Koordination",
                        "verified_cv_evidence": "Invented team leadership",
                    },
                ],
                "clarifying_questions": [{"question": "SAP?", "target_keyword": "SAP"}],
            }
        ),
    )
    plan = await heavy_grounding.analyze_heavy_offer(
        _source(), "Projektleiter: SAP, Koordination", "en"
    )
    assert plan["target_language"] == "de"
    assert len(plan["semantic_bridges"]) == 1
    assert plan["clarifying_questions"][0]["keyword"] == "SAP"


async def test_offer_plan_bridges_use_the_exact_scored_term(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    model = AsyncMock(
        return_value={
            "clean_role_title": "IT Specialist",
            "conceptual_and_transferable": [
                "Installation",
                "software installation",
            ],
            "semantic_bridges": [
                {
                    "offer_phrase": "software installation",
                    "verified_cv_evidence": "Installed systems and drivers.",
                },
                {
                    "offer_phrase": "installation",
                    "verified_cv_evidence": "Installed systems and drivers.",
                },
            ],
        }
    )
    monkeypatch.setattr(heavy_grounding, "complete_json", model)
    plan = await heavy_grounding.analyze_heavy_offer(
        _source(),
        "IT Specialist: software installation",
        "en",
        scored_terms=["Installation"],
    )
    assert plan["ats_score_terms"] == ["Installation"]
    assert [bridge["offer_phrase"] for bridge in plan["semantic_bridges"]] == [
        "Installation"
    ]
    assert '"Installation"' in model.await_args.kwargs["prompt"]
    validator = model.await_args.kwargs["response_validator"]
    with pytest.raises(ValueError, match="1 unclassified"):
        validator({"conceptual_and_transferable": [], "verifiable_requirements": []})
    assert validator({"conceptual_and_transferable": ["Installation"]}) == {
        "conceptual_and_transferable": ["Installation"]
    }


async def test_offer_plan_only_asks_about_concrete_missing_requirements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    monkeypatch.setattr(
        heavy_grounding,
        "complete_json",
        AsyncMock(
            return_value={
                "clean_role_title": "IT Specialist",
                "verifiable_requirements": [
                    "3 years of experience",
                    "communication",
                    "Jira",
                ],
                "clarifying_questions": [
                    {
                        "target_keyword": "3 years of experience",
                        "question": "How many years?",
                        "question_kind": "tool",
                    },
                    {
                        "target_keyword": "communication",
                        "question": "Can you communicate?",
                        "question_kind": "tool",
                    },
                    {
                        "target_keyword": "Jira",
                        "question": "Have you used Jira?",
                        "question_kind": "tool",
                    },
                ],
            }
        ),
    )
    plan = await heavy_grounding.analyze_heavy_offer(
        _source(), "IT Specialist: 3 years of experience, communication, Jira", "en"
    )
    assert [question["keyword"] for question in plan["clarifying_questions"]] == [
        "Jira"
    ]


async def test_grounded_bridge_is_kept_in_single_alignment_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    source = _source()
    source["workExperience"][0]["description"] = ["Prowadziłem dokumentację projektu."]
    model = AsyncMock(
        return_value={
            "clean_role_title": "Koordynator",
            "conceptual_and_transferable": ["dokumentacja projektowa"],
            "semantic_bridges": [
                {
                    "requirement": "dokumentacja projektowa",
                    "quote": "dokumentację projektu",
                }
            ],
            "professional_skill_terms": ["dokumentacja projektowa"],
        }
    )
    monkeypatch.setattr(heavy_grounding, "complete_json", model)
    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    plan = await heavy_grounding.analyze_heavy_offer(
        source,
        "Koordynator: dokumentacja projektowa",
        "pl",
        scored_terms=["dokumentacja projektowa"],
    )
    assert model.await_count == 1
    assert model.await_args.kwargs["operation_name"] == "heavy_ats_plan"
    assert plan["semantic_bridges"][0]["offer_phrase"] == "dokumentacja projektowa"
    assert plan["semantic_bridges"][0]["section"] == "workExperience"
    assert plan["semantic_bridges"][0]["entry_id"] == 1
    assert "dokumentacja projektowa" in plan["professional_skill_terms"]


async def test_hard_bridge_accepts_literal_substring_without_promoting_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    monkeypatch.setattr(
        heavy_grounding,
        "complete_json",
        AsyncMock(
            return_value={
                "clean_role_title": "Engineer",
                "verifiable_requirements": ["Docker"],
                "conceptual_and_transferable": [],
                "semantic_bridges": [
                    {
                        "offer_phrase": "Docker",
                        "verified_cv_evidence": "Website for a dog breeder",
                    }
                ],
                "professional_skill_terms": ["Docker"],
            }
        ),
    )
    plan = await heavy_grounding.analyze_heavy_offer(
        _source(), "Engineer with Docker", "en", scored_terms=["Docker"]
    )
    assert plan["semantic_bridges"][0]["entry_id"] == 2
    assert plan["semantic_bridges"][0]["section"] == "personalProjects"
    assert plan["professional_skill_terms"] == []


@pytest.mark.parametrize("approved_ids,expected_bridges", [([], 0), (["q1"], 1)])
async def test_offer_plan_uses_only_approved_answer_evidence(
    monkeypatch: pytest.MonkeyPatch,
    approved_ids: list[str],
    expected_bridges: int,
) -> None:
    from unittest.mock import AsyncMock

    from app.services import heavy_grounding

    monkeypatch.setattr(heavy_grounding, "get_llm_config", lambda: None)
    monkeypatch.setattr(heavy_grounding, "get_model_name", lambda config: "test")
    monkeypatch.setattr(
        heavy_grounding, "get_safe_max_tokens", lambda *args, **kwargs: 8192
    )
    model = AsyncMock(
        return_value={
            "clean_role_title": "Engineer",
            "verifiable_requirements": ["Docker"],
            "conceptual_and_transferable": [],
            "confirmed_answer_ids": approved_ids,
            "semantic_bridges": [
                {
                    "offer_phrase": "Docker",
                    "verified_cv_evidence": "Used Docker in the Syberis project",
                }
            ],
        }
    )
    monkeypatch.setattr(heavy_grounding, "complete_json", model)
    plan = await heavy_grounding.analyze_heavy_offer(
        _source(),
        "Engineer with Docker",
        "en",
        answers=[
            {
                "id": "q1",
                "keyword": "Docker",
                "answer": "Used Docker in the Syberis project",
            }
        ],
        scored_terms=["Docker"],
    )
    assert len(plan["semantic_bridges"]) == expected_bridges
    assert '"confirmed_answers": []' in model.await_args.kwargs["prompt"]
