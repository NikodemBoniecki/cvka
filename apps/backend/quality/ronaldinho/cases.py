"""Synthetic, independent candidate and offer pairs for RONALDINHO evaluation."""

from typing import Any


def job(title: str, company: str, years: str, *details: str) -> dict[str, Any]:
    """Create a source experience entry."""
    return {
        "title": title,
        "company": company,
        "years": years,
        "description": list(details),
    }


def case(
    name: str,
    summary: str,
    offer: str,
    jobs: list[dict[str, Any]],
    skills: list[str],
    *,
    education: list[dict[str, Any]] | None = None,
    projects: list[dict[str, Any]] | None = None,
    answers: list[dict[str, Any]] | None = None,
    language: str = "pl",
) -> dict[str, Any]:
    """Build a structured source with stable entry identifiers."""
    for index, entry in enumerate(jobs, 1):
        entry["id"] = index
    return {
        "name": name,
        "source": {
            "personalInfo": {"name": "Kandydat Testowy"},
            "summary": summary,
            "workExperience": jobs,
            "education": education or [],
            "personalProjects": projects or [],
            "additional": {
                "technicalSkills": skills,
                "softSkills": [],
                "languages": [],
                "certificationsTraining": [],
                "awards": [],
            },
            "sectionMeta": [],
            "customSections": {},
        },
        "offer": offer,
        "language": language,
        "answers": answers or [],
    }


CASES = [
    case(
        "student",
        "Student informatyki, szukam pierwszej pracy związanej z analizą danych.",
        "Młodszy analityk danych. Raporty w Excelu, zapytania SQL, prezentacja wyników.",
        [],
        ["Excel", "SQL", "Python"],
        education=[
            {
                "id": 1,
                "institution": "Uczelnia A",
                "degree": "Informatyka",
                "years": "2022–2026",
                "description": "Bazy danych i statystyka.",
            }
        ],
        projects=[
            {
                "id": 1,
                "name": "Analiza sprzedaży",
                "role": "Autor",
                "years": "2025",
                "description": [
                    "Oczyściłem dane w Excelu i przygotowałem zapytania SQL.",
                    "Zaprezentowałem wyniki na zajęciach.",
                ],
            }
        ],
    ),
    case(
        "junior",
        "Młodszy specjalista wsparcia z doświadczeniem w obsłudze zgłoszeń.",
        "Wsparcie IT. Rejestracja zgłoszeń w Jira, konfiguracja urządzeń, eskalacja incydentów.",
        [
            job(
                "Młodszy specjalista wsparcia",
                "Firma A",
                "06.2024–12.2024",
                "Rejestrowałem zgłoszenia i przekazywałem trudniejsze sprawy administratorom.",
            ),
            job(
                "Stażysta IT",
                "Firma B",
                "03.2024–05.2024",
                "Przygotowywałem laptopy według instrukcji zespołu.",
            ),
        ],
        ["Windows", "Jira"],
    ),
    case(
        "specialist",
        "Specjalistka sprzedaży i obsługi klienta.",
        "Specjalista sprzedaży B2B. CRM, przygotowywanie ofert, obsługa klientów i raportowanie.",
        [
            job(
                "Specjalista obsługi klienta",
                "Firma A",
                "2022–2025",
                "Przygotowywałam oferty i aktualizowałam dane klientów w CRM.",
                "Obsługiwałam reklamacje i przekazywałam raport tygodniowy.",
            ),
            job(
                "Asystent sprzedaży",
                "Firma B",
                "2020–2022",
                "Wprowadzałam zamówienia do systemu i kontaktowałam się z klientami.",
            ),
        ],
        ["CRM", "Excel"],
    ),
    case(
        "senior",
        "Kierownik zespołu operacyjnego, odpowiadam za planowanie pracy i jakość obsługi.",
        "Operations Manager. Zarządzanie zespołem, planowanie zasobów, raportowanie KPI.",
        [
            job(
                "Kierownik operacji",
                "Firma A",
                "2021–2025",
                "Zarządzałem zespołem 12 osób i planowałem miesięczne grafiki.",
                "Monitorowałem czas obsługi i omawiałem wyniki z zespołem.",
            ),
            job(
                "Koordynator",
                "Firma B",
                "2017–2021",
                "Koordynowałem zadania pięciu pracowników.",
            ),
        ],
        ["Excel", "Raportowanie KPI"],
    ),
    case(
        "career_change",
        "Nauczycielka zainteresowana przejściem do koordynacji projektów.",
        "Asystent projektu. Planowanie harmonogramów, kontakt z uczestnikami, dokumentacja.",
        [
            job(
                "Nauczyciel",
                "Placówka A",
                "2019–2025",
                "Planowałam harmonogram zajęć i koordynowałam organizację wycieczek.",
                "Prowadziłam dokumentację i kontakt z rodzicami.",
            )
        ],
        ["Excel", "Google Workspace"],
    ),
    case(
        "missing_tool",
        "Specjalista raportowania z doświadczeniem w arkuszach kalkulacyjnych.",
        "Analityk BI. Tworzenie raportów w Power BI, SQL i wizualizacja danych.",
        [
            job(
                "Specjalista raportowania",
                "Firma A",
                "2022–2025",
                "Przygotowywałem raporty w Excelu na podstawie eksportów z systemu.",
                "Pisałem zapytania SQL do zestawień miesięcznych.",
            )
        ],
        ["Excel", "SQL"],
        answers=[
            {
                "id": "q1",
                "keyword": "Power BI",
                "answer_mode": "options",
                "fact_kind": "technical_skill",
                "level": "basic",
            }
        ],
    ),
    case(
        "missing_credential",
        "Kandydat do pracy w magazynie z doświadczeniem w kompletacji.",
        "Magazynier. Kompletacja zamówień. Wymagane uprawnienia UDT na wózki widłowe.",
        [
            job(
                "Pracownik magazynu",
                "Firma A",
                "2023–2025",
                "Kompletowałem zamówienia i sprawdzałem zgodność przesyłek.",
            )
        ],
        ["Obsługa skanera"],
        answers=[
            {
                "id": "q1",
                "keyword": "Uprawnienia UDT",
                "answer_mode": "yes_no",
                "fact_kind": "credential",
                "cv_label": "Uprawnienia UDT",
                "answer": "no",
            }
        ],
    ),
    case(
        "other_language",
        "Specjalista ds. zakupów z doświadczeniem w porównywaniu ofert dostawców.",
        "Procurement Specialist. Compare supplier bids, maintain purchase records and negotiate terms.",
        [
            job(
                "Specjalista ds. zakupów",
                "Firma A",
                "2020–2025",
                "Porównywałem oferty dostawców i prowadziłem rejestr zamówień.",
                "Negocjowałem terminy dostaw z dostawcami.",
            )
        ],
        ["Excel"],
        language="en",
    ),
    case(
        "long_resume",
        "Inżynier jakości z doświadczeniem w kontroli procesów produkcyjnych.",
        "Inżynier jakości. Analiza niezgodności, audyty wewnętrzne, dokumentacja jakościowa.",
        [
            job(
                "Inżynier jakości",
                "Firma A",
                "2021–2025",
                "Analizowałem niezgodności i przygotowywałem dokumentację jakościową.",
                "Uczestniczyłem w audytach wewnętrznych.",
                "Prowadziłem rejestr działań korygujących i sprawdzałem terminy ich realizacji.",
                "Przygotowywałem miesięczne zestawienia przyczyn braków dla kierownika.",
            ),
            job(
                "Technik jakości",
                "Firma B",
                "2017–2021",
                "Wykonywałem pomiary i zapisywałem wyniki kontroli.",
                "Sprawdzałem zgodność partii z dokumentacją techniczną.",
                "Zgłaszałem odchylenia inżynierowi jakości.",
                "Aktualizowałem instrukcje pomiarowe po zatwierdzeniu zmian.",
            ),
            job(
                "Operator produkcji",
                "Firma C",
                "2014–2017",
                "Obsługiwałem linię zgodnie z instrukcją stanowiskową.",
                "Zapisywałem parametry produkcji na kartach zmianowych.",
                "Przekazywałem kolejnym zmianom informacje o przestojach.",
            ),
            job(
                "Pracownik magazynu",
                "Firma D",
                "2012–2014",
                "Przyjmowałem dostawy i sprawdzałem ilości materiałów.",
                "Rejestrowałem rozbieżności w dokumentach przyjęcia.",
                "Przygotowywałem materiały do wydania na produkcję.",
            ),
            job(
                "Pomocnik magazyniera",
                "Firma E",
                "2010–2012",
                "Kompletowałem materiały według list pobrań.",
                "Brałem udział w inwentaryzacji zapasów.",
            ),
            job(
                "Pracownik sezonowy",
                "Firma F",
                "2009–2010",
                "Pakowałem wyroby i przygotowywałem etykiety wysyłkowe.",
                "Sprawdzałem liczbę sztuk w opakowaniach.",
            ),
        ],
        ["Excel", "Kontrola jakości"],
        education=[
            {
                "id": 1,
                "institution": "Uczelnia B",
                "degree": "Inżynieria produkcji",
                "years": "2015–2019",
            }
        ],
        projects=[
            {
                "id": 1,
                "name": "Rejestr niezgodności",
                "role": "Autor",
                "years": "2022",
                "description": [
                    "Przygotowałem arkusz do rejestrowania przyczyn braków."
                ],
            }
        ],
    ),
]
