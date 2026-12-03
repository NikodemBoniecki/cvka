"""Keep experience requirements out of the ATS skills denominator."""

from app.services.improver import _validate_keyword_result
from app.services.refiner import job_keyword_terms


def test_year_qualified_industry_requirement_is_not_a_skill() -> None:
    extracted = _validate_keyword_result(
        {
            "required_skills": [
                "Doświadczenie w bankowości lub IT",
                "Doświadczenie w prowadzeniu projektów",
                "Jira",
            ],
            "preferred_skills": [],
            "keywords": ["IT", "Jira"],
            "experience_requirements": [
                "1 rok doświadczenia w zakresie pracy w bankowości lub IT",
                "Doświadczenie w prowadzeniu projektów",
            ],
        }
    )
    assert extracted["required_skills"] == [
        "Doświadczenie w prowadzeniu projektów",
        "Jira",
    ]
    assert len(extracted["experience_requirements"]) == 2


def test_logistics_are_excluded_from_ats_terms() -> None:
    extracted = _validate_keyword_result(
        {
            "required_skills": ["Python", "Praca w weekendy"],
            "preferred_skills": [],
            "keywords": ["Python", "Praca w weekendy"],
            "requirement_categories": {
                "hard_skills_and_tools": ["Python"],
                "responsibilities_and_processes": ["Analiza danych"],
                "behavioral_traits": ["Samodzielność"],
                "logistics_and_conditions": ["Praca w weekendy"],
            },
        }
    )
    assert extracted["required_skills"] == ["Python"]
    assert job_keyword_terms(extracted) == ["Python", "Analiza danych", "Samodzielność"]
