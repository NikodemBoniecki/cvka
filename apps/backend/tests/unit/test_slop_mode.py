from app.prompts.templates import IMPROVE_PROMPT_OPTIONS
from app.services.heavy_grounding import requires_interview, uses_direct_writer
from app.services.heavy_plus_rewrite import _remove_duplicate_links


def test_slop_is_registered_as_an_interview_direct_writer() -> None:
    option_ids = {option["id"] for option in IMPROVE_PROMPT_OPTIONS}

    assert "slop" in option_ids
    assert requires_interview("slop")
    assert uses_direct_writer("slop")


def test_slop_removes_duplicate_contact_and_project_links() -> None:
    resume = {
        "personalInfo": {
            "website": "https://example.com/profile/",
            "linkedin": "linkedin.com/in/candidate",
            "github": "github.com/candidate",
        },
        "personalProjects": [
            {"github": "github.com/candidate/project", "website": None}
        ],
        "customSections": {
            "links": {
                "sectionType": "stringList",
                "items": [
                    {"title": "example.com/profile", "url": None},
                    {"title": "linkedin.com/in/candidate", "url": None},
                    {"title": "github.com/candidate/project", "url": None},
                    {"title": "Other source", "url": "https://other.example"},
                ],
                "strings": None,
                "text": None,
            }
        },
    }

    result = _remove_duplicate_links(resume)

    assert result["customSections"]["links"]["items"] == [
        {"title": "Other source", "url": "https://other.example"}
    ]
