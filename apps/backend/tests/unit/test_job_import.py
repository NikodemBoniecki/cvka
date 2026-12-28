"""Regression tests for extracting clean job offer content from portals."""

import json

import pytest

from app.services.job_import import (
    JobImportError,
    _format_offer,
    _OfferHTMLParser,
    _olx_page,
    _pracuj_page,
    _summary_sentence,
    _validate_search_url,
)


def test_structured_offer_does_not_append_navigation_and_page_chrome():
    parser = _OfferHTMLParser()
    parser.feed(
        """
        <html><body>
          <nav>Przejdź do treści ogłoszenia Pracodawcy Asystent AI</nav>
          <main>
            <h2>Twój zakres obowiązków</h2>
            <p>Obsługa zgłoszeń i wsparcie techniczne użytkowników.</p>
            <footer>Niestety, nie wspieramy Twojej przeglądarki</footer>
          </main>
        </body></html>
        """
    )
    posting = {
        "title": "Helpdesk (Outsourcing IT) / I linia wsparcia",
        "hiringOrganization": {"name": "LIZARD Sp. z o.o."},
        "responsibilities": ["Obsługa zgłoszeń i wsparcie techniczne użytkowników."],
        "qualifications": ["Dwa lata doświadczenia w helpdesku."],
        "jobBenefits": ["Elastyczny czas pracy"],
    }

    role, company, content = _format_offer(
        parser,
        posting,
        "https://www.pracuj.pl/praca/helpdesk,oferta,123",
    )

    assert role == "Helpdesk (Outsourcing IT) / I linia wsparcia"
    assert company == "LIZARD Sp. z o.o."
    assert "Obsługa zgłoszeń i wsparcie techniczne użytkowników." in content
    assert content.count("Obsługa zgłoszeń i wsparcie techniczne użytkowników.") == 1
    assert "Dwa lata doświadczenia w helpdesku." in content
    assert "Elastyczny czas pracy" in content
    assert "Przejdź do treści ogłoszenia" not in content
    assert "Asystent AI" not in content
    assert "Niestety, nie wspieramy Twojej przeglądarki" not in content


def test_search_url_accepts_filtered_searches_from_both_portals():
    pracuj = "https://www.pracuj.pl/praca?wp=Pozna%C5%84&pn=3"
    pracuj_it = "https://it.pracuj.pl/praca?wp=Pozna%C5%84&pn=3"
    olx = "https://www.olx.pl/praca/informatyka/poznan/?search%5Bdist%5D=30"

    assert _validate_search_url(pracuj) == pracuj
    assert _validate_search_url(pracuj_it) == pracuj_it
    assert _validate_search_url(olx) == olx


@pytest.mark.parametrize(
    "url",
    [
        "https://www.pracuj.pl/praca/role,oferta,123",
        "https://example.com/praca?wp=Poznan",
        "http://www.olx.pl/praca/informatyka/poznan/",
    ],
)
def test_search_url_rejects_offer_links_and_other_hosts(url: str):
    with pytest.raises(JobImportError):
        _validate_search_url(url)


def test_pracuj_search_page_returns_offer_links_and_page_size():
    state = {
        "props": {
            "pageProps": {
                "searchCriteria": {"pn": 1, "rop": 50},
                "dehydratedState": {
                    "queries": [
                        {
                            "queryKey": ["jobOffers"],
                            "state": {
                                "data": {
                                    "groupedOffersTotalCount": 101,
                                    "groupedOffers": [
                                        {
                                            "jobTitle": "Specjalista IT",
                                            "companyName": "Firma A",
                                            "jobDescription": "Obsługa systemów i użytkowników",
                                            "offers": [
                                                {
                                                    "offerAbsoluteUri": "https://www.pracuj.pl/praca/specjalista-it,oferta,123",
                                                    "displayWorkplace": "Poznań",
                                                }
                                            ],
                                        }
                                    ],
                                }
                            },
                        }
                    ]
                },
            }
        }
    }
    html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(state)
        + "</script>"
    )

    offers, total_groups, page_size = _pracuj_page(html)

    assert total_groups == 101
    assert page_size == 50
    assert offers == [
        {
            "source_url": "https://www.pracuj.pl/praca/specjalista-it,oferta,123",
            "role": "Specjalista IT",
            "company": "Firma A",
            "location": "Poznań",
            "summary": "Obsługa systemów i użytkowników.",
        }
    ]


def test_olx_search_state_extracts_first_api_page_link():
    state = {
        "listing": {
            "listing": {
                "totalElements": 42,
                "links": {
                    "first": "https://www.olx.pl/api/v1/offers?offset=0&limit=40",
                    "self": "https://www.olx.pl/api/v1/offers?offset=40&limit=40",
                },
            }
        }
    }
    assignment = "window.__PRERENDERED_STATE__=" + json.dumps(json.dumps(state))

    listing, api_url = _olx_page(assignment)

    assert listing["totalElements"] == 42
    assert api_url.endswith("offset=0&limit=40")


def test_summary_is_one_sentence_and_stays_concise():
    summary = _summary_sentence(
        "Instalacja systemów alarmowych w Poznaniu. Dalsze obowiązki i wymagania."
    )

    assert summary == "Instalacja systemów alarmowych w Poznaniu."


def test_summary_drops_the_portals_responsibilities_heading():
    assert (
        _summary_sentence(
            "Twój zakres obowiązków, pozyskiwanie darczyńców na ulicach miast"
        )
        == "Pozyskiwanie darczyńców na ulicach miast."
    )
