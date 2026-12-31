"""Regression tests for extracting clean job offer content from portals."""

import json
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from app.services.job_import import (
    JobImportError,
    _format_offer,
    _get_same_host,
    _OfferHTMLParser,
    _olx_page,
    _pracuj_page,
    _summary_sentence,
    _validate_search_url,
    import_job_search,
    validate_offer_url,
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


def test_search_url_accepts_encoded_pracuj_category_and_filters():
    url = (
        "https://www.pracuj.pl/praca/administracja%20biurowa;cc,5001"
        "?wp=Grunwaldzka%2C+Pozna%C5%84&rd=30&et=1%2C3%2C17&sc=0"
        "&latitude=52.3944738&longitude=16.8608969"
    )

    assert _validate_search_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.pracuj.pl/praca/administracja%20biurowa%3Bcc%2C5001%2C5002?et=1%2C3&wm=hybrid",
        "https://www.pracuj.pl/praca/ksiegowosc;cc,5001,5002?et=1%2C3&wm=hybrid",
        "https://www.pracuj.pl/praca/administracja;kw?cc=5001&wp=Pozna%C5%84",
        "https://www.pracuj.pl/praca/wroclaw;wp/ostatnich%207%20dni;p,7?wm=remote",
        "https://www.pracuj.pl/praca?cc=5001&et=1%2C3&wm=remote&wp=Pozna%C5%84",
        "https://it.pracuj.pl/praca/informatyka;cc,1001,1002?et=1",
    ],
)
def test_search_url_accepts_supported_pracuj_path_and_query_filters(url: str):
    assert _validate_search_url(url) == url


def test_search_url_accepts_olx_category_city_query_and_search_filters():
    url = (
        "https://www.olx.pl/praca/poznan/administracja-i-ksiegowosc/"
        "q-asystent/?search%5Bdist%5D=30&search%5Bsort_by%5D=created_at%3Adesc"
    )

    assert _validate_search_url(url) == url


def test_search_url_accepts_exact_nested_olx_filter_shape() -> None:
    url = (
        "https://www.olx.pl/praca/poznan/?search%5Bdist%5D=50"
        "&search%5Border%5D=created_at:desc"
        "&search%5Bfilter_enum_type%5D%5B0%5D=fulltime"
        "&search%5Bfilter_enum_mandatory_cv%5D%5B0%5D=mandatory"
    )

    assert _validate_search_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.olx.pl/praca/",
        "https://www.olx.pl/praca/poznan/",
        "https://www.olx.pl/praca/poznan/administracja-i-ksiegowosc/",
    ],
)
def test_search_url_accepts_olx_category_and_nested_category_paths(url: str) -> None:
    assert _validate_search_url(url) == url


def test_olx_d_offer_url_is_a_supported_single_offer():
    url = "https://www.olx.pl/d/oferta/pracownik-biurowy-CID4-ID1a2B3c.html"

    assert validate_offer_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.pracuj.pl/praca/specjalista-ds-administracji%2Coferta%2C1005086227",
        "https://www.olx.pl/oferta/praca/pracownik-biurowy-CID4-ID1a2B3c.html",
        "https://www.olx.pl/d/oferta/pracownik-biurowy-CID4-ID1a2B3c.html",
    ],
)
def test_supported_portal_offer_detail_url_families(url: str) -> None:
    assert validate_offer_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.pracuj.pl/sitemap.xml",
        "https://www.olx.pl/pracodawca/example/",
        "https://partner.example/jobs/123",
    ],
)
def test_offer_import_rejects_sitemaps_profiles_and_partner_pages(url: str) -> None:
    with pytest.raises(JobImportError, match="public HTTPS offer link"):
        validate_offer_url(url)


@pytest.mark.asyncio
async def test_search_redirect_to_partner_is_rejected() -> None:
    async def redirect_to_partner(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://partner.example/jobs"})

    transport = httpx.MockTransport(redirect_to_partner)
    async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
        with pytest.raises(JobImportError, match="outside the supported portal"):
            await _get_same_host(
                client,
                "https://www.pracuj.pl/praca?cc=5001",
                {"pracuj.pl", "www.pracuj.pl"},
                "/praca",
            )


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


@pytest.mark.asyncio
async def test_pracuj_import_requests_encoded_category_search_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = (
        "https://www.pracuj.pl/praca/administracja%20biurowa;cc,5001"
        "?wp=Grunwaldzka%2C+Pozna%C5%84&rd=30&et=1%2C3%2C17&sc=0"
        "&latitude=52.3944738&longitude=16.8608969"
    )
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
                                    "groupedOffersTotalCount": 1,
                                    "groupedOffers": [
                                        {
                                            "jobTitle": "Asystent biura",
                                            "companyName": "Firma A",
                                            "jobDescription": "Obsługa administracji biurowej.",
                                            "offers": [
                                                {
                                                    "offerAbsoluteUri": (
                                                        "https://www.pracuj.pl/praca/"
                                                        "asystent-biura,oferta,123"
                                                    ),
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
    requested_urls = []

    async def get_page(
        client: httpx.AsyncClient,
        requested_url: str,
        allowed_hosts: set[str],
        path_prefix: str,
    ) -> httpx.Response:
        requested_urls.append(requested_url)
        return httpx.Response(
            200,
            text=html,
            request=httpx.Request("GET", requested_url),
        )

    monkeypatch.setattr("app.services.job_import._get_same_host", get_page)

    result = await import_job_search(url)

    assert requested_urls == [url]
    assert result["total_count"] == 1
    assert result["offers"][0]["role"] == "Asystent biura"


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [403, 429])
async def test_search_import_reports_portal_request_restrictions(
    monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    async def reject_request(*args: object, **kwargs: object) -> httpx.Response:
        request = httpx.Request("GET", "https://www.olx.pl/praca/")
        response = httpx.Response(status_code, request=request)
        raise httpx.HTTPStatusError(
            "portal response", request=request, response=response
        )

    monkeypatch.setattr("app.services.job_import._get_same_host", reject_request)

    with pytest.raises(JobImportError, match=f"HTTP {status_code}"):
        await import_job_search("https://www.olx.pl/praca/")


@pytest.mark.asyncio
async def test_pracuj_pagination_preserves_repeated_filter_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = "https://www.pracuj.pl/praca?et=1&et=3&wm=remote&wp=Pozna%C5%84&pn=1"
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
                                    "groupedOffersTotalCount": 51,
                                    "groupedOffers": [],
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
    requested_urls = []

    async def get_page(
        client: httpx.AsyncClient,
        requested_url: str,
        allowed_hosts: set[str],
        path_prefix: str,
    ) -> httpx.Response:
        requested_urls.append(requested_url)
        return httpx.Response(
            200,
            text=html,
            request=httpx.Request("GET", requested_url),
        )

    monkeypatch.setattr("app.services.job_import._get_same_host", get_page)

    await import_job_search(url)

    query = parse_qsl(urlsplit(requested_urls[1]).query, keep_blank_values=True)
    assert query.count(("et", "1")) == 1
    assert query.count(("et", "3")) == 1
    assert ("wm", "remote") in query
    assert ("wp", "Poznań") in query
    assert ("pn", "2") in query


@pytest.mark.asyncio
async def test_pracuj_search_starts_from_first_page_when_url_has_pn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = "https://www.pracuj.pl/praca?cc=5001&et=1%2C3&pn=3"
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
                                    "groupedOffersTotalCount": 51,
                                    "groupedOffers": [],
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
    requested_urls = []

    async def get_page(
        client: httpx.AsyncClient,
        requested_url: str,
        allowed_hosts: set[str],
        path_prefix: str,
    ) -> httpx.Response:
        requested_urls.append(requested_url)
        return httpx.Response(
            200,
            text=html,
            request=httpx.Request("GET", requested_url),
        )

    monkeypatch.setattr("app.services.job_import._get_same_host", get_page)

    await import_job_search(url)

    assert parse_qsl(urlsplit(requested_urls[0]).query) == [
        ("cc", "5001"),
        ("et", "1,3"),
        ("pn", "1"),
    ]
    assert parse_qsl(urlsplit(requested_urls[1]).query) == [
        ("cc", "5001"),
        ("et", "1,3"),
        ("rop", "50"),
        ("pn", "2"),
    ]


@pytest.mark.asyncio
async def test_olx_search_pagination_preserves_filters_and_d_offer_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = (
        "https://www.olx.pl/praca/poznan/administracja-i-ksiegowosc/"
        "q-asystent/?search%5Bdist%5D=30&search%5Bsort_by%5D=created_at%3Adesc"
    )
    api_url = (
        "https://www.olx.pl/api/v1/offers?offset=0&limit=40"
        "&search%5Bquery%5D=asystent&search%5Bdist%5D=30"
        "&search%5Bdist%5D=50&search%5Bsort_by%5D=created_at%3Adesc"
    )
    state = {
        "listing": {
            "listing": {
                "totalElements": 41,
                "links": {"first": api_url},
                "ads": [
                    {
                        "url": (
                            "https://www.olx.pl/d/oferta/pracownik-biurowy-"
                            "CID4-ID1a2B3c.html"
                        ),
                        "title": "Pracownik biurowy",
                        "description": "Obsługa biura i dokumentów.",
                        "user": {"name": "Firma A"},
                        "location": {"pathName": "Poznań"},
                    }
                ],
            }
        }
    }
    html = "window.__PRERENDERED_STATE__=" + json.dumps(json.dumps(state))
    requested_urls = []

    async def get_page(
        client: httpx.AsyncClient,
        requested_url: str,
        allowed_hosts: set[str],
        path_prefix: str,
    ) -> httpx.Response:
        requested_urls.append(requested_url)
        if requested_url == url:
            return httpx.Response(
                200, text=html, request=httpx.Request("GET", requested_url)
            )
        return httpx.Response(
            200,
            json={"data": []},
            request=httpx.Request("GET", requested_url),
        )

    monkeypatch.setattr("app.services.job_import._get_same_host", get_page)

    result = await import_job_search(url)

    assert len(requested_urls) == 2
    query = parse_qsl(urlsplit(requested_urls[1]).query, keep_blank_values=True)
    assert query.count(("search[dist]", "30")) == 1
    assert query.count(("search[dist]", "50")) == 1
    assert ("search[query]", "asystent") in query
    assert ("search[sort_by]", "created_at:desc") in query
    assert result["offers"][0]["role"] == "Pracownik biurowy"
    assert result["offers"][0]["source_url"].startswith("https://www.olx.pl/d/oferta/")


@pytest.mark.asyncio
async def test_olx_nested_filters_survive_api_normalization_and_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = (
        "https://www.olx.pl/praca/poznan/?search%5Bdist%5D=50"
        "&search%5Bdist%5D=50"
        "&search%5Border%5D=created_at:desc"
        "&search%5Bfilter_enum_type%5D%5B0%5D=fulltime"
        "&search%5Bfilter_enum_mandatory_cv%5D%5B0%5D=mandatory"
    )
    api_url = "https://www.olx.pl/api/v1/offers?offset=0&limit=1"
    state = {
        "listing": {
            "listing": {
                "totalElements": 2,
                "links": {"first": api_url},
                "ads": [
                    {
                        "url": "https://www.olx.pl/oferta/praca/fulltime-one-CID4-IDone.html",
                        "title": "Full-time role one",
                        "description": "First matching offer.",
                        "user": {"name": "Employer One"},
                        "location": {"pathName": "Poznań"},
                    }
                ],
            }
        }
    }
    html = "window.__PRERENDERED_STATE__=" + json.dumps(json.dumps(state))
    requested_urls = []

    async def get_page(
        client: httpx.AsyncClient,
        requested_url: str,
        allowed_hosts: set[str],
        path_prefix: str,
    ) -> httpx.Response:
        requested_urls.append(requested_url)
        if requested_url == url:
            return httpx.Response(
                200, text=html, request=httpx.Request("GET", requested_url)
            )
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "url": "https://www.olx.pl/oferta/praca/fulltime-two-CID4-IDtwo.html",
                        "title": "Full-time role two",
                        "description": "Second matching offer.",
                        "user": {"name": "Employer Two"},
                        "location": {"pathName": "Poznań"},
                    }
                ]
            },
            request=httpx.Request("GET", requested_url),
        )

    monkeypatch.setattr("app.services.job_import._get_same_host", get_page)

    result = await import_job_search(url)

    assert requested_urls[0] == url
    paged_query = parse_qsl(urlsplit(requested_urls[1]).query, keep_blank_values=True)
    assert paged_query.count(("search[dist]", "50")) == 2
    assert ("search[dist]", "50") in paged_query
    assert ("search[order]", "created_at:desc") in paged_query
    assert ("search[filter_enum_type][0]", "fulltime") in paged_query
    assert ("search[filter_enum_mandatory_cv][0]", "mandatory") in paged_query
    assert [offer["role"] for offer in result["offers"]] == [
        "Full-time role one",
        "Full-time role two",
    ]


@pytest.mark.asyncio
async def test_olx_import_returns_first_page_with_partial_metadata_after_403(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = "https://www.olx.pl/praca/poznan/?search%5Bdist%5D=50"
    api_url = "https://www.olx.pl/api/v1/offers?offset=0&limit=40"
    state = {
        "listing": {
            "listing": {
                "totalElements": 570,
                "links": {"first": api_url},
                "ads": [
                    {
                        "url": f"https://www.olx.pl/oferta/praca/role-{index % 49}-CID4-ID{index % 49}.html",
                        "title": f"Role {index}",
                        "description": f"Offer number {index}.",
                        "user": {"name": "Employer"},
                        "location": {"pathName": "Poznań"},
                    }
                    for index in range(52)
                ],
            }
        }
    }
    html = "window.__PRERENDERED_STATE__=" + json.dumps(json.dumps(state))
    requested_urls = []

    async def get_page(
        client: httpx.AsyncClient,
        requested_url: str,
        allowed_hosts: set[str],
        path_prefix: str,
    ) -> httpx.Response:
        requested_urls.append(requested_url)
        if requested_url == url:
            return httpx.Response(
                200, text=html, request=httpx.Request("GET", requested_url)
            )
        return httpx.Response(403, request=httpx.Request("GET", requested_url))

    monkeypatch.setattr("app.services.job_import._get_same_host", get_page)

    result = await import_job_search(url)

    assert len(requested_urls) == 2
    assert len(result["offers"]) == 52
    assert result["total_count"] == 570
    assert result["partial"] is True
    assert result["blocked_page"] == 2
    assert result["http_status"] == 403
    assert "52 of 570" in result["warning"]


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
