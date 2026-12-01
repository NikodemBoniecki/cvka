"""Regression tests for extracting clean job offer content from portals."""

from app.services.job_import import _format_offer, _OfferHTMLParser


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
