from app.prompts.heavy_simple import HEAVY_SIMPLE_REWRITE_PROMPT
from app.prompts.heavy_simple2 import (
    HEAVY_SIMPLE2_FACT_CHECK_PROMPT,
    HEAVY_SIMPLE2_REWRITE_PROMPT,
)
from app.prompts.templates import IMPROVE_PROMPT_OPTIONS
from app.services.heavy_grounding import requires_interview, uses_direct_writer


def test_heavysimple2_is_registered_as_an_interview_direct_writer() -> None:
    option_ids = {option["id"] for option in IMPROVE_PROMPT_OPTIONS}

    assert "heavysimple2" in option_ids
    assert requires_interview("heavysimple2")
    assert uses_direct_writer("heavysimple2")


def test_heavysimple2_uses_positive_answer_evidence_without_forcing_every_answer() -> (
    None
):
    assert "Nie musisz umieszczać każdej odpowiedzi A/B w CV" in (
        HEAVY_SIMPLE2_REWRITE_PROMPT
    )
    assert "Nie przenoś do CV informacji o tym, czego kandydat nie robił" in (
        HEAVY_SIMPLE2_REWRITE_PROMPT
    )
    assert "podstawowy lub pośredni kontakt" in HEAVY_SIMPLE2_REWRITE_PROMPT
    assert "podstawowy lub pośredni kontakt" not in HEAVY_SIMPLE_REWRITE_PROMPT


def test_heavysimple2_fact_check_removes_negative_and_hedged_claims() -> None:
    assert "Usuń z CV kandydackie zastrzeżenia o brakach" in (
        HEAVY_SIMPLE2_FACT_CHECK_PROMPT
    )
    assert "Usuń również eufemizmy tych zastrzeżeń" in (HEAVY_SIMPLE2_FACT_CHECK_PROMPT)
    assert "podstawowy lub pośredni kontakt" in HEAVY_SIMPLE2_FACT_CHECK_PROMPT


def test_heavysimple2_lists_only_specific_confirmed_skills() -> None:
    assert "Nigdy nie łącz różnych umiejętności słowami „lub” ani „albo”" in (
        HEAVY_SIMPLE2_REWRITE_PROMPT
    )
    assert "nie przemianowuj ich na frazy z oferty" in (HEAVY_SIMPLE2_REWRITE_PROMPT)
    assert "Nie łącz dwóch umiejętności spójnikiem „lub” albo „albo”" in (
        HEAVY_SIMPLE2_FACT_CHECK_PROMPT
    )


def test_heavysimple2_uses_a_broader_candidate_centered_headline() -> None:
    assert "samą nazwą szerszego profilu lub obszaru zawodowego" in (
        HEAVY_SIMPLE2_REWRITE_PROMPT
    )
    assert "Nie pisz w nim, że osoba jest kandydatem, aplikuje ani ubiega się o stanowisko" in (
        HEAVY_SIMPLE2_REWRITE_PROMPT
    )
    assert "opisuje osobę jako kandydata albo mówi, że aplikuje" in (
        HEAVY_SIMPLE2_FACT_CHECK_PROMPT
    )
    assert "dokładnego tytułu stanowiska" in HEAVY_SIMPLE2_FACT_CHECK_PROMPT


def test_heavysimple2_maps_and_reorders_evidence_for_the_offer() -> None:
    assert "przyporządkuj im konkretne dowody" in HEAVY_SIMPLE2_REWRITE_PROMPT
    assert "nie kopiuj automatycznie kolejności z CV źródłowego" in (
        HEAVY_SIMPLE2_REWRITE_PROMPT
    )
    assert "Nie zostawiaj trafnego punktu bez zmian" in HEAVY_SIMPLE2_REWRITE_PROMPT
    assert "wyeksponować ten związek" in HEAVY_SIMPLE2_REWRITE_PROMPT
