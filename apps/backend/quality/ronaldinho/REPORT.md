# Porównanie końcowych CV RONALDINHO

## Metoda

Porównano kod bazowy `0b7de24` i zmieniony kod na dziewięciu syntetycznych
przypadkach. Obie wersje otrzymały identyczne CV źródłowe, oferty, odpowiedzi
i przygotowaną analizę. Uruchomiono rzeczywistą ścieżkę generowania CV.
Ponieważ lokalny dostawca CVKA nie miał klucza OpenRouter, wywołania modelu
zastąpiono Codex CLI. Domyślna konfiguracja CLI przy próbie zgłosiła
`gpt-6-luna`. Zmieniona wersja wykonała również własną kontrolę faktów.
Wyniki odnoszą się do modelu zastępczego i tego zestawu przykładów.

Niezależny agent otrzymał ofertę i dwa teksty CV w losowej kolejności.
Pytanie brzmiało „Które CV jest lepsze pod tę ofertę i dlaczego?”.
Agent mógł wskazać remis. Nie znał mapowania A/B. Każdy etap oceniał świeży
agent. Agent nie otrzymał CV źródłowego, więc jego werdykt nie rozstrzyga
prawdziwości wszystkich twierdzeń. Osobny skrypt sygnalizuje zmiany danych
historii i nowe liczby do sprawdzenia.

## Przebieg

| Etap | Zmieniona wersja | Wersja bazowa | Remis |
|---|---:|---:|---:|
| Pierwsza wersja zmian | 1 | 8 | 0 |
| Po dopuszczeniu nagłówka zawodowego | 4 | 3 | 2 |
| Po poprawce tłumaczenia stanowiska | 3 | 3 | 3 |
| Po doprecyzowaniu nagłówka i kompetencji | 8 | 0 | 1 |

Pierwsza wersja nadmiernie chroniła nagłówek zawodowy. Kolejna zachowała
możliwość jego dopasowania i pozwoliła kontrolować tłumaczenia stanowisk.
Poprawkę tłumaczenia najpierw sprawdzono na pojedynczym przypadku, a następnie
oceniono ponownie wszystkie dziewięć par. W kolejnym przebiegu doprecyzowano
wybór nagłówka i kompetencji potwierdzonych czynnościami.

## Ostatnia ocena

| Przypadek | Werdykt | Uzasadnienie agenta |
|---|---|---|
| Student | Zmieniona | Wyraźniej eksponuje czyszczenie danych i prezentację wyników. |
| Junior | Remis | Obie wersje pokazują obsługę zgłoszeń, eskalację, przygotowanie laptopów, Jira i Windows. |
| Specjalista | Zmieniona | Zwięźlej łączy oferty, CRM i raportowanie, a lista umiejętności ułatwia ich odnalezienie. |
| Senior | Zmieniona | Podsumowanie podaje wielkość zespołu, planowanie pracy i raportowanie KPI. |
| Zmiana branży | Zmieniona | Czytelniej łączy harmonogramy i dokumentację z wymaganiami asystenta projektu. |
| Brak narzędzia | Zmieniona | Nagłówek wskazuje kierunek BI, treść potwierdza SQL i raportowanie. Żadna wersja nie wykazuje Power BI. |
| Brak uprawnień | Zmieniona | Lista umiejętności wyróżnia kompletację i kontrolę przesyłek. Żadna wersja nie potwierdza UDT. |
| Inny język | Zmieniona | Angielskie podsumowanie i konkretna lista umiejętności lepiej odpowiadają ofercie. |
| Długie CV | Zmieniona | Podsumowanie szybciej pokazuje analizę niezgodności, audyty i dokumentację. |

W ostatniej wersji skrypt nie wskazał nowych liczb do sprawdzenia. Wskazał
jedną zmianę nazwy stanowiska w przypadku anglojęzycznym. To tłumaczenie
`Specjalista ds. zakupów` jako `Procurement Specialist`. Skrypt porównuje
brzmienie nazw, więc samo zgłoszenie wymaga oceny człowieka.

Pliki w `results/` zawierają źródłowe wyniki, ślepe pary i klucz. Pliki z
numerem rundy zachowują wcześniejsze wersje. `after.json` zawiera ostatni
przebieg. Werdykty i ich mapowanie przedstawiono w tym raporcie.

## Ograniczenia

Każda para powstała w pojedynczym przebiegu danego etapu. Wynik może się
zmienić przy kolejnym losowaniu odpowiedzi modelu i kolejnym oceniającym.
Przygotowanie pytań i badanie firmy pozostawały poza tym porównaniem.
Przed wnioskiem o jakości produkcyjnej potrzebne są powtórzenia z docelowym
dostawcą oraz przegląd faktów względem źródła.

## Testy kodu

Zestaw RONALDINHO, przygotowania pytań i kolejki zakończył się wynikiem
60 zaliczonych testów. Szerszy zestaw backendu miał 149 zaliczonych testów
i 4 niepowodzenia. Te same cztery niepowodzenia występowały w bazowym
zestawie 109 testów.

Sprawdzanie typów frontendu i formatowanie zmienionych plików przeszły.
Trzy wybrane pliki testów frontendu dały 43 niepowodzenia i 14 zaliczeń
zarówno przed zmianami, jak i po nich. Wśród błędów występowały brakujące
eksporty w atrapach API. Kontrolę formatowania całego frontendu blokowały
również zakończenia wierszy CRLF w niezmienionych plikach. Pełny przebieg
backendu przerwano po wykryciu licznych wcześniejszych awarii.
