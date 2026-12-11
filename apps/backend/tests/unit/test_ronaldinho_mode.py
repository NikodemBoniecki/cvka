from app.prompts.ronaldinho import RONALDINHO_REWRITE_PROMPT
from app.prompts.templates import IMPROVE_PROMPT_OPTIONS
from app.services.heavy_grounding import (
    requires_interview,
    ronaldinho_writer_answers,
    uses_direct_writer,
    valid_ronaldinho_answers,
    writer_interview_answers,
)
from app.services.resume_preservation import localize_ronaldinho_section_labels


def test_ronaldinho_is_registered_as_an_interview_direct_writer() -> None:
    option_ids = {option["id"] for option in IMPROVE_PROMPT_OPTIONS}

    assert "ronaldinho" in option_ids
    assert requires_interview("ronaldinho")
    assert uses_direct_writer("ronaldinho")


def test_ronaldinho_prompt_keeps_interview_text_out_of_skills() -> None:
    assert (
        "Nigdy nie kopiuj tam tekstu zaznaczonej czynności" in RONALDINHO_REWRITE_PROMPT
    )
    assert "nagłówki standardowych i niestandardowych sekcji" in (
        RONALDINHO_REWRITE_PROMPT
    )


def test_writer_gets_a_b_c_guidance_without_copyable_b_or_c_answers() -> None:
    answers = writer_interview_answers(
        [
            {
                "id": "q1",
                "keyword": "Jira",
                "level": "used",
                "context": "Używałem Jira do obsługi zgłoszeń.",
            },
            {
                "id": "q2",
                "keyword": "Confluence",
                "level": "basic",
                "context": "Znam Confluence tylko z krótkiego wdrożenia.",
            },
            {
                "id": "q3",
                "keyword": "Kubernetes",
                "level": "none",
                "context": "Nie mam doświadczenia z Kubernetes.",
            },
        ]
    )
    prepared = str(answers)

    assert "Używałem Jira do obsługi zgłoszeń." in prepared
    assert "Znam Confluence tylko z krótkiego wdrożenia." not in prepared
    assert "Nie mam doświadczenia z Kubernetes." not in prepared
    assert "never copy this answer" in prepared
    assert "Omit this topic entirely" in prepared


def test_ronaldinho_translates_inherited_standard_section_headings() -> None:
    resume = {
        "sectionMeta": [
            {"key": "summary", "displayName": "Summary"},
            {"key": "workExperience", "displayName": "Work Experience"},
            {"key": "preset:languages", "displayName": "Languages"},
        ]
    }

    translated = localize_ronaldinho_section_labels(resume, "pl")

    assert [section["displayName"] for section in translated["sectionMeta"]] == [
        "Podsumowanie",
        "Doświadczenie",
        "Języki",
    ]
    assert resume["sectionMeta"][0]["displayName"] == "Summary"


def test_ronaldinho_actions_are_bound_to_a_selected_resume_entry() -> None:
    source = {
        "workExperience": [
            {"title": "IT Support", "company": "Example Co", "years": "2023-2025"}
        ],
        "personalProjects": [{"name": "Helpdesk App", "years": "2022"}],
    }
    answers = [
        {
            "id": "q1",
            "keyword": "Jira",
            "activities": ["Tworzenie i aktualizacja zgłoszeń"],
            "context_id": "workExperience:0",
            "none": False,
        },
        {
            "id": "q2",
            "keyword": "Raportowanie",
            "activities": [],
            "context_id": "",
            "none": True,
        },
    ]

    assert valid_ronaldinho_answers(source, answers)
    prepared = ronaldinho_writer_answers(source, answers)
    assert prepared[0]["confirmed_actions"] == ["Tworzenie i aktualizacja zgłoszeń"]
    assert prepared[0]["cv_context"]["section"] == "workExperience"
    assert prepared[0]["cv_context"]["entry_index"] == 0
    assert prepared[1]["status"] == "none"

    answers[0]["context_id"] = "workExperience:8"
    assert not valid_ronaldinho_answers(source, answers)
    assert valid_ronaldinho_answers(source, [])
