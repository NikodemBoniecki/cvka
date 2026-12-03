"""Keep experience requirements out of the ATS skills denominator."""

from app.services.improver import _validate_keyword_result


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
