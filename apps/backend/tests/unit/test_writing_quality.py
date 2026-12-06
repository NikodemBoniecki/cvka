"""Writing rules, score and the rewrite fact check (no LLM)."""

from app.services.writing_quality import (
    check_writing,
    detect_resume_language,
    fact_violations,
    hard_paths,
    iter_writing_units,
    path_for_original,
    scrub_em_dashes,
    writing_report,
    writing_score,
)


def _resume(*bullets: str, summary: str = "", styles: list[str] | None = None) -> dict:
    entry: dict = {"title": "Engineer", "company": "Acme", "description": list(bullets)}
    if styles is not None:
        entry["descriptionStyles"] = styles
    return {"summary": summary, "workExperience": [entry]}


def _rules(data: dict, language: str = "en") -> set[tuple[str, str]]:
    return {(f.path, f.rule) for f in check_writing(data, language)}


def test_units_cover_summary_and_all_description_rows() -> None:
    data = _resume(
        "Built X", "Heading", summary="Engineer.", styles=["bullet", "plain"]
    )
    assert list(iter_writing_units(data)) == [
        ("summary", "Engineer."),
        ("workExperience[0].description[0]", "Built X"),
        ("workExperience[0].description[1]", "Heading"),
    ]


def test_plain_paragraph_is_checked_without_bullet_only_rules() -> None:
    data = _resume(
        "Odpowiedzialny za obsługę klientów",
        "Wdrażanie systemu raportowego",
        styles=["plain", "plain"],
    )
    rules = _rules(data, "pl")
    assert ("workExperience[0].description[0]", "weak_opener") in rules
    assert writing_report(data, "pl").score is not None


def test_plain_paragraphs_participate_in_grammatical_voice_check() -> None:
    data = _resume(
        "Wdrożyłem system raportowy dla zespołu",
        "Wdrażanie systemu raportowego dla zespołu",
        styles=["bullet", "plain"],
    )
    assert _rules(data, "pl") >= {("workExperience[0].description[1]", "mixed_voice")}


def test_language_detection_uses_resume_text_and_configured_fallback() -> None:
    polish = _resume(
        "Prowadziłem zajęcia i rozwijałem umiejętności programowania dla uczniów"
    )
    english = _resume("Led workshops and developed programming skills for students")
    assert detect_resume_language(polish, "en") == "pl"
    assert detect_resume_language(english, "pl") == "en"


def test_polish_rules_cover_openers_cliches_length_and_mixed_voice() -> None:
    long_bullet = "Prowadziłem " + " ".join(["warsztaty"] * 40)
    data = _resume(
        "Odpowiedzialny za obsługę klientów",
        "Pomoc przy wdrożeniu systemu",
        "Pomoc przy organizacji wydarzeń",
        "Pomoc przy szkoleniu zespołu",
        "Dynamiczny specjalista szukający nowych wyzwań",
        "Wdrożyłem system raportowy dla zespołu",
        "Wdrażanie systemu raportowego dla zespołu",
        long_bullet,
    )

    findings = check_writing(data, "pl")
    rules = {(finding.path, finding.rule) for finding in findings}

    assert ("workExperience[0].description[0]", "weak_opener") in rules
    assert ("workExperience[0].description[1]", "weak_opener") in rules
    assert ("workExperience[0].description[4]", "ai_phrase") in rules
    assert ("workExperience[0].description[7]", "long_bullet") in rules
    assert ("workExperience[0].description[6]", "mixed_voice") in rules


def test_fact_check_accepts_common_polish_case_endings_for_names() -> None:
    assert (
        fact_violations(
            "Współpraca z Microsoftem przy migracji danych",
            "Migracja danych do Microsoft",
        )
        == []
    )
    assert (
        fact_violations(
            "Pracowałem w systemie SAP przy automatyzacji raportów",
            "Automatyzowałem raporty w SAP-ie",
        )
        == []
    )


def test_long_dashes_and_double_hyphen_are_hard_but_single_hyphen_is_allowed() -> None:
    data = _resume(
        "Built the API — used by 3 teams",
        "Cut costs – 20%",
        "Cut costs -- 20%",
        "Built a co-op tool",
    )
    rules = _rules(data)
    assert ("workExperience[0].description[0]", "em_dash") in rules
    assert ("workExperience[0].description[1]", "em_dash") in rules
    assert ("workExperience[0].description[2]", "em_dash") in rules
    assert ("workExperience[0].description[3]", "em_dash") not in rules
    assert hard_paths(check_writing(data)) == [
        "workExperience[0].description[0]",
        "workExperience[0].description[1]",
        "workExperience[0].description[2]",
    ]


def test_weak_openers_are_hard_and_strong_verbs_are_not() -> None:
    data = _resume(
        "Responsible for the billing service",
        "Helped with onboarding 4 hires",
        "Worked on search",
        "Led the billing migration for 12 services",
    )
    rules = _rules(data)
    for j in range(3):
        assert (f"workExperience[0].description[{j}]", "weak_opener") in rules
    assert ("workExperience[0].description[3]", "weak_opener") not in rules


def test_soft_rules() -> None:
    long_bullet = "Built " + " ".join(["thing"] * 40)
    data = _resume(
        "I built my first service",
        "Leveraged Kafka for 2 pipelines",
        long_bullet,
        "Built the search page",
    )
    rules = _rules(data)
    assert ("workExperience[0].description[0]", "first_person") in rules
    assert ("workExperience[0].description[1]", "ai_phrase") in rules
    assert ("workExperience[0].description[2]", "long_bullet") in rules
    assert not any(rule == "no_metric" for _, rule in rules)
    assert all(f.severity == "soft" for f in check_writing(data))


def test_duplicate_opener_flags_each_repeat_in_one_role() -> None:
    data = _resume("Built A in 1 week", "Built B in 2 weeks", "Built C in 3 weeks")
    duplicates = [f.path for f in check_writing(data) if f.rule == "duplicate_opener"]
    assert duplicates == [
        "workExperience[0].description[1]",
        "workExperience[0].description[2]",
    ]


def test_duplicate_opener_ignores_repeated_noun_phrases() -> None:
    data = _resume("Customer support requests", "Customer support operations")
    assert not any(f.rule == "duplicate_opener" for f in check_writing(data))


def test_duplicate_openers_are_scoped_to_each_role() -> None:
    data = {
        "workExperience": [
            {
                "title": "Engineer",
                "description": [
                    "Designed the billing API",
                    "Designed the migration plan",
                    "Implemented the data pipeline",
                ],
            },
            {
                "title": "Developer",
                "description": ["Designed the search page"],
            },
        ],
        "personalProjects": [
            {
                "name": "Portfolio",
                "description": ["Built the home page", "Built the contact form"],
            }
        ],
    }

    duplicates = [
        finding.path
        for finding in check_writing(data)
        if finding.rule == "duplicate_opener"
    ]

    assert duplicates == ["workExperience[0].description[1]"]


def test_non_english_checks_long_dashes_without_language_specific_rules() -> None:
    data = _resume(
        "Responsable de la API — 3 equipos",
        "Coordinación de ventas – 20%",
        "Ayudé con el soporte",
    )
    assert _rules(data, "es") == {
        ("workExperience[0].description[0]", "em_dash"),
        ("workExperience[0].description[1]", "em_dash"),
    }


def test_polish_purpose_clause_is_a_weak_opener_but_direct_first_person_is_valid() -> (
    None
):
    data = _resume(
        "Aby połączyć system z narzędziami, wykorzystałem Python i PostgreSQL",
        "Zintegrowałem system z Pythonem i PostgreSQL",
        "W celu skrócenia procesu wdrożyłem automatyzację",
    )
    rules = _rules(data, "pl")
    assert ("workExperience[0].description[0]", "weak_opener") in rules
    assert ("workExperience[0].description[1]", "weak_opener") not in rules
    assert ("workExperience[0].description[2]", "weak_opener") in rules


def test_score_rewards_clean_bullets() -> None:
    clean = _resume("Led the migration of 12 services to Kubernetes")
    dirty = _resume("Responsible for the migration — of services")
    assert writing_report(clean).score == 100
    # 100 - 40 (em dash) - 40 (weak opener)
    assert writing_report(dirty).score == 20
    assert writing_score({}, []) is None


def test_fact_check_accepts_a_faithful_rewrite() -> None:
    before = "Responsible for migrating 12 services to Kubernetes at Acme"
    after = "Migrated 12 services to Kubernetes at Acme, ending manual deploys"
    assert fact_violations(before, after, known_terms=["Kubernetes"]) == []


def test_fact_check_rejects_added_and_dropped_numbers() -> None:
    assert "added_number" in fact_violations(
        "Built the API", "Built the API for 40% faster loads"
    )
    assert "dropped_number" in fact_violations("Built 3 APIs", "Built several APIs")


def test_fact_check_normalizes_spelled_polish_numbers_and_grouped_digits() -> None:
    assert (
        fact_violations("Mam pięć lat doświadczenia", "Mam 5 lat doświadczenia") == []
    )
    assert (
        fact_violations(
            "Mam dwadzieścia pięć lat doświadczenia", "Mam 25 lat doświadczenia"
        )
        == []
    )
    assert fact_violations("One hundred and five users", "105 users") == []
    assert (
        fact_violations("Obsłużyłem 10000 klientów", "Obsłużyłem 10 000 klientów") == []
    )
    assert (
        fact_violations("Obsłużyłem 1000000 klientów", "Obsłużyłem 1,000,000 klientów")
        == []
    )


def test_fact_check_rejects_dropped_and_added_names() -> None:
    dropped = fact_violations(
        "Built dashboards in Grafana for SRE", "Built dashboards for SRE"
    )
    assert any(v.startswith("dropped_term") and "grafana" in v for v in dropped)
    added = fact_violations("Built dashboards", "Built dashboards in Grafana")
    assert any(v.startswith("added_term") and "grafana" in v for v in added)


def test_fact_check_known_skills_both_directions() -> None:
    assert fact_violations(
        "Wrote python jobs", "Wrote jobs", known_terms=["python"]
    ) == ["dropped_skill:python"]
    assert fact_violations(
        "Wrote jobs", "Wrote python jobs", known_terms=["python"]
    ) == ["added_skill:python"]


def test_fact_check_allows_forced_keywords_only() -> None:
    before = "Deployed services to the cloud"
    after = "Deployed services to AWS using Terraform"
    assert fact_violations(before, after, allowed_additions=["AWS", "Terraform"]) == []
    assert fact_violations(before, after, allowed_additions=["AWS"]) == [
        "added_term:terraform"
    ]


def test_fact_check_ignores_sentence_case_moves() -> None:
    before = "Managed the release train. Shipping weekly cut rollbacks"
    after = "Ran the weekly release train, which cut rollbacks"
    assert fact_violations(before, after) == []


def test_scrub_em_dashes() -> None:
    assert scrub_em_dashes("Built X — used by Y") == "Built X, used by Y"
    assert scrub_em_dashes("Built X – used by Y") == "Built X, used by Y"
    assert scrub_em_dashes("Built X -- used by Y") == "Built X, used by Y"
    assert scrub_em_dashes("co-op") == "co-op"


def test_path_for_original_prefers_a_unique_text_match() -> None:
    data = _resume("Built X", "Built  y", "Built X")
    assert path_for_original(data, "built Y", "workExperience[0].description[0]") == (
        "workExperience[0].description[1]"
    )
    # Two identical lines: the model's own path stands.
    assert path_for_original(data, "Built X", "workExperience[0].description[2]") == (
        "workExperience[0].description[2]"
    )
    assert path_for_original(data, None, "summary") == "summary"
