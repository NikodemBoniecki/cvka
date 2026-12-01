"""Heavy restructuring must survive finalization and confirmation."""

import copy

from app.services.resume_preservation import (
    finalize_ai_resume,
    validate_confirmed_resume,
)


def test_heavy_condensation_survives_finalize_and_confirm(sample_resume: dict) -> None:
    candidate = copy.deepcopy(sample_resume)
    entry = candidate["workExperience"][0]
    entry["description"] = [" ".join(entry["description"])]
    final = finalize_ai_resume(sample_resume, candidate, allow_restructured_rows=True)
    assert final["workExperience"][0]["description"] == entry["description"]
    assert not validate_confirmed_resume(
        sample_resume, final, allow_restructured_rows=True
    )
    assert (
        len(
            finalize_ai_resume(sample_resume, candidate)["workExperience"][0][
                "description"
            ]
        )
        > 1
    )


def test_heavy_still_protects_identity_and_rejects_empty_entries(
    sample_resume: dict,
) -> None:
    candidate = copy.deepcopy(sample_resume)
    candidate["workExperience"][0]["company"] = "Invented employer"
    candidate["workExperience"][0]["description"] = []
    final = finalize_ai_resume(sample_resume, candidate, allow_restructured_rows=True)
    assert (
        final["workExperience"][0]["company"]
        == sample_resume["workExperience"][0]["company"]
    )
    assert (
        final["workExperience"][0]["description"]
        == sample_resume["workExperience"][0]["description"]
    )
