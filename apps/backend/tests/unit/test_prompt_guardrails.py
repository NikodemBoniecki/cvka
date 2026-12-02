"""Content guards on the resume-tailoring prompts."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from app.prompts.heavy import HEAVY_REWRITE_PROMPT
from app.prompts.refinement import KEYWORD_INJECTION_PROMPT
from app.prompts.templates import (
    COVER_LETTER_PROMPT,
    CRITICAL_TRUTHFULNESS_RULES,
    DIFF_IMPROVE_PROMPT,
    DIFF_STRATEGY_INSTRUCTIONS,
    EXTRACT_KEYWORDS_PROMPT,
    INTERVIEW_PREP_PROMPT,
)
from app.services.cover_letter import generate_cover_letter
from app.services.improver import _contextual_skill_hints


class TestJdIncorporationIsDefault:
    def test_diff_prompt_reframes_by_default(self):
        assert "Follow the selected strategy's level of change" in DIFF_IMPROVE_PROMPT
        assert "reframe" in DIFF_IMPROVE_PROMPT.lower()

    def test_keyword_injection_targets_every_section_by_default(self):
        assert (
            "Choose only sections where the master resume provides relevant evidence"
            in KEYWORD_INJECTION_PROMPT
        )
        assert (
            "do not force a keyword into every section"
            in KEYWORD_INJECTION_PROMPT.lower()
        )

    def test_cover_letter_reframes_in_jd_terminology(self):
        assert "terminology" in COVER_LETTER_PROMPT.lower()


class TestCoverLetterWritingApproach:
    @pytest.mark.parametrize("custom", ["", "broken {missing}", "broken {"])
    async def test_generator_formats_default_and_fallback_with_source_data(
        self, custom: str
    ) -> None:
        resume = {"summary": "Built Python APIs serving 50K requests/day {verified}"}
        job = "Backend engineer at Acme: improve API reliability {platform}"
        with (
            patch(
                "app.services.cover_letter.load_config_file",
                return_value={"cover_letter_prompt": custom},
            ),
            patch(
                "app.services.cover_letter.complete",
                new_callable=AsyncMock,
                return_value="  Letter body\n",
            ) as complete,
        ):
            result = await generate_cover_letter(resume, job, "es")

        assert result == "Letter body"
        complete.assert_awaited_once()
        assert complete.call_args.kwargs["prompt"] == COVER_LETTER_PROMPT.format(
            resume_data=json.dumps(resume),
            job_description=job,
            output_language="Spanish",
        )

    async def test_generator_preserves_custom_prompt_override(self) -> None:
        custom = "Custom style: {resume_data}\n{job_description}\n{output_language}"
        with (
            patch(
                "app.services.cover_letter.load_config_file",
                return_value={"cover_letter_prompt": custom},
            ),
            patch(
                "app.services.cover_letter.complete",
                new_callable=AsyncMock,
                return_value="Letter",
            ) as complete,
        ):
            await generate_cover_letter({"summary": "API engineer"}, "Acme role", "en")

        assert (
            complete.call_args.kwargs["prompt"]
            == 'Custom style: {"summary": "API engineer"}\nAcme role\nEnglish'
        )

    def test_uses_specific_four_part_structure(self) -> None:
        assert "Opening hook" in COVER_LETTER_PROMPT
        assert "Match paragraph" in COVER_LETTER_PROMPT
        assert "Company-fit paragraph" in COVER_LETTER_PROMPT
        assert "Closing" in COVER_LETTER_PROMPT
        assert "under one page" in COVER_LETTER_PROMPT
        assert "3-4 concise paragraphs" in COVER_LETTER_PROMPT

    def test_selects_evidence_instead_of_rehashing_resume(self) -> None:
        assert "two or three strongest evidence-backed matches" in COVER_LETTER_PROMPT
        assert "measurable results when the resume provides them" in COVER_LETTER_PROMPT
        assert "instead of rehashing resume bullets" in COVER_LETTER_PROMPT

    def test_requires_specific_company_fit_without_fake_research(self) -> None:
        assert (
            "product, mission, project, customer, culture signal, or challenge"
            in COVER_LETTER_PROMPT
        )
        assert "instead of inventing research" in COVER_LETTER_PROMPT
        assert "generic flattery" in COVER_LETTER_PROMPT

    def test_calibrates_region_tone_and_special_circumstances(self) -> None:
        assert "US, UK, or AU/NZ" in COVER_LETTER_PROMPT
        assert "match its tone" in COVER_LETTER_PROMPT
        assert (
            "career transition, employment gap, overqualification, or underqualification"
            in COVER_LETTER_PROMPT
        )

    def test_avoids_generic_opening_and_uses_safe_greeting(self) -> None:
        assert (
            'Never open with "I am writing to express my interest"'
            in COVER_LETTER_PROMPT
        )
        assert 'otherwise use "Dear Hiring Manager"' in COVER_LETTER_PROMPT
        assert "Never invent a name" in COVER_LETTER_PROMPT


class TestAntiFabricationClausesPresent:
    def test_diff_prompt_protects_hard_facts_and_allows_heavy_inference(self):
        assert (
            "Never change an employer, job title, date, project identity"
            in DIFF_IMPROVE_PROMPT
        )
        heavy = DIFF_STRATEGY_INSTRUCTIONS["heavy"]
        assert "broad professional inference" in heavy
        assert "Do not default to a light paraphrase" in heavy
        assert "Rewrite the summary and relevant bullets substantially" in heavy
        assert (
            "Do not let a minimal-edit preference override the heavy rewrite strategy"
            in DIFF_IMPROVE_PROMPT
        )

    def test_legacy_heavy_prompt_protects_hard_facts_and_allows_inference(self):
        rules = CRITICAL_TRUTHFULNESS_RULES["heavy"]
        assert "Keep employer names, job titles, employment dates" in rules
        assert "infer matching responsibilities, methods, tools and outcomes" in rules
        assert "Do not invent numerical results" in rules

    def test_keyword_injection_keeps_no_invent_clauses(self):
        assert (
            "do not invent new content, metrics, or work history"
            in KEYWORD_INJECTION_PROMPT
        )
        assert (
            "Do NOT add skills, technologies, or certifications not in the master resume"
            in KEYWORD_INJECTION_PROMPT
        )

    def test_cover_letter_keeps_no_invent_clauses(self):
        assert (
            "Do NOT invent experience, skills, metrics, motivations, company facts"
            in COVER_LETTER_PROMPT
        )
        assert "proven experience supports it" in COVER_LETTER_PROMPT

    def test_interview_prep_keeps_no_fabrication_guardrails(self):
        assert "Do NOT invent experience" in INTERVIEW_PREP_PROMPT
        assert (
            "tools, employers, metrics, certifications, skills" in INTERVIEW_PREP_PROMPT
        )
        assert "Skill gaps are preparation targets only" in INTERVIEW_PREP_PROMPT
        assert "Do NOT translate JSON property names" in INTERVIEW_PREP_PROMPT
        assert "role_fit_analysis" in INTERVIEW_PREP_PROMPT
        assert "talking_points" in INTERVIEW_PREP_PROMPT


def test_heavy_mode_authorizes_contextual_inference_without_a_planner():
    assert "even\n   when those words or activities are absent" in HEAVY_REWRITE_PROMPT
    assert "The source bullet wording is disposable" in HEAVY_REWRITE_PROMPT
    assert "EVERY bullet in EVERY `workExperience`" in HEAVY_REWRITE_PROMPT
    assert "For EVERY item in `required_skills`" in HEAVY_REWRITE_PROMPT
    assert "Do not hide a requirement only in the summary" in HEAVY_REWRITE_PROMPT
    assert "employer names, job titles, employment dates" in HEAVY_REWRITE_PROMPT
    assert "These identity facts are the only" in HEAVY_REWRITE_PROMPT


def test_keyword_extraction_requests_atomic_skill_labels():
    assert "one concise, atomic" in EXTRACT_KEYWORDS_PROMPT
    assert "not a full sentence" in EXTRACT_KEYWORDS_PROMPT
    assert "key_responsibilities" in EXTRACT_KEYWORDS_PROMPT


def test_heavy_mode_maps_requested_skills_to_matching_context_only():
    data = {
        "personalProjects": [
            {"name": "Website redesign", "description": ["Responsive website"]}
        ]
    }
    hints = _contextual_skill_hints(data, {"required_skills": ["Figma", "Linux"]})
    assert hints == [
        {
            "skill": "Figma",
            "evidence_path": "personalProjects[0].description[0]",
            "context": "website/design",
        }
    ]
    assert (
        _contextual_skill_hints(
            {"personalProjects": [{"name": "CLI tool", "description": ["API tool"]}]},
            {"required_skills": ["Figma"]},
        )
        == []
    )


def test_heavy_mode_maps_elastic_siem_only_to_it_context():
    data = {
        "workExperience": [
            {
                "title": "IT Support",
                "description": [
                    "Administered Linux servers and investigated security alerts"
                ],
            }
        ]
    }
    assert _contextual_skill_hints(data, {"required_skills": ["Elastic SIEM"]}) == [
        {
            "skill": "Elastic SIEM",
            "evidence_path": "workExperience[0].description[0]",
            "context": "security/siem",
        }
    ]


def test_polish_reporting_context_suggests_excel_but_not_unrelated_data_tools():
    data = {
        "workExperience": [
            {
                "title": "Pracownik administracyjny",
                "description": ["Przygotowywanie raportów i zestawień w arkuszach."],
            }
        ]
    }
    hints = _contextual_skill_hints(
        data,
        {"required_skills": ["MS Excel", "Power Query", "Power BI", "SQL"]},
    )
    assert hints == [
        {
            "skill": "MS Excel",
            "evidence_path": "workExperience[0].description[0]",
            "context": "office/admin/reporting, data/reporting",
        }
    ]


def test_generic_system_context_does_not_suggest_linux_or_siem():
    data = {
        "workExperience": [
            {
                "title": "Technik",
                "description": ["Konfiguracja urządzeń elektronicznych."],
            }
        ]
    }
    assert (
        _contextual_skill_hints(data, {"required_skills": ["Linux", "Elastic SIEM"]})
        == []
    )
