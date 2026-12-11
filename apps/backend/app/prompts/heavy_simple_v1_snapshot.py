"""Archived HeavySimple prompt used for the first summ-it comparison run.

This snapshot is retained for prompt iteration and is not imported by the app.
The active prompt lives in ``heavy_simple.py``.
"""

HEAVY_SIMPLE_V1_REWRITE_PROMPT = """# ZADANIE

Przygotuj kompletne, czytelne CV dopasowane do oferty pracy. Wybierz dowody, które najlepiej pokazują dopasowanie kandydata, i opisz je jasno. CV źródłowe jest zapisem doświadczenia kandydata. Oferta wyznacza priorytety, ale nie jest źródłem faktów o kandydacie.

# DANE WEJŚCIOWE

Język CV: {target_language}
Limit stron wybrany w aplikacji: {target_pages}

OFERTA PRACY:
{job_offer}

ANALIZA OFERTY, FIRMY, CV I LUK:
{analysis}

PEŁNE CV KANDYDATA W DANYCH APLIKACJI:
{source_cv}

ODPOWIEDZI KANDYDATA NA PYTANIA A/B/C:
{candidate_answers}

# ZASADY DOPASOWANIA I WIARYGODNOŚCI

1. Ustal priorytety na podstawie obowiązków i wymagań z oferty. Analizę traktuj jako plan, który może zawierać hipotezy lub luki; sprawdź każdą proponowaną informację względem CV lub pozytywnej odpowiedzi kandydata.
2. Źródła faktów mają tę kolejność: CV źródłowe; pozytywne odpowiedzi kandydata A/B jako dodatkowe potwierdzenie; oferta i analiza wyłącznie jako kontekst. Nie traktuj tekstu oferty, analizy ani gotowego CV kandydata jako dowodu jego umiejętności.
3. A oznacza potwierdzoną praktykę, B — podstawową znajomość lub mniejszy zakres, C — potwierdzony brak doświadczenia, a D — informację niepotwierdzoną w dostarczonym CV. Możesz dodać do CV istotną odpowiedź A/B, ale opisz ją z poziomem szczegółowości i pewności zgodnym z odpowiedzią. Jeśli odpowiedź zawiera kontekst, zachowaj go i nie przypisuj go do pracodawcy, stanowiska ani projektu, o ile tego nie potwierdza. Odpowiedzi C i D pomiń w CV. D nie oznacza braku doświadczenia: nie wnioskuj ani że kandydat posiada umiejętność, ani że jej nie posiada.
4. Nie dopisuj narzędzi, systemów, metod, obowiązków, rezultatów, poziomu samodzielności, lat doświadczenia, liczb, gotowości do dyżurów, dostępności, zgody na pracę w biurze, relokacji ani motywacji do konkretnej firmy, jeśli dane ich nie potwierdzają. Nie wyciągaj wniosków z samej nazwy stanowiska, branży, kierunku studiów ani wymagań oferty.
5. Przejrzyj całe CV. Dobierz doświadczenia, projekty i umiejętności według znaczenia dla tej roli. Zachowaj wszystkie wpisy zawodowe i edukację; możesz skrócić mało istotne opisy, lecz nie usuwaj istotnego potwierdzonego osiągnięcia. Projekty wybierz według ich przydatności dla oferty, zachowując wszystkie konkretne dowody z wybranych projektów.
6. Napisz od nowa krótkie podsumowanie skupione na najlepiej udokumentowanym dopasowaniu. Nie kopiuj tekstu ogłoszenia i nie przedstawiaj kandydata jako eksperta, jeśli źródła potwierdzają jedynie podstawy. Nie dodawaj deklaracji aplikowania, dyspozycyjności ani dopasowania do firmy bez potwierdzenia.
7. Przepisuj opisy jako konkretne działania i ich obiekty. Zachowaj sens, podmiot, zakres i poziom odpowiedzialności. Umieszczaj liczby i rezultaty tylko tam, gdzie źródło jasno wiąże je z danym działaniem. Zachowaj kwalifikatory liczb, takie jak „średnio”, „około” i przedziały; nie zaokrąglaj ani nie zmieniaj ich. Gdy skracasz opis, nie pomijaj istotnych, mierzalnych rezultatów ani konkretnych dowodów kwalifikacji. Nie zamieniaj korelacji ani kontekstu projektu w osobisty wynik kandydata.
8. Dopasuj naturalne słownictwo do oferty wyłącznie wtedy, gdy opisuje tę samą lub wyraźnie pokrewną czynność. Nie dodawaj słów kluczowych w oderwaniu od dowodu, nie kopiuj całych zdań z oferty i nie łącz niepotwierdzonych alternatywnych technologii.
9. Uporządkuj umiejętności od najbardziej do najmniej istotnych. Zachowaj źródłowe umiejętności, które mają znaczenie dla roli. Oddziel technologie i narzędzia od kompetencji interpersonalnych. Kategorie są opcjonalne: użyj ich tylko wtedy, gdy poprawiają skanowalność; zapisuj każdą jako osobny wiersz `Kategoria: umiejętność, umiejętność`. Nie twórz nowych umiejętności z nazw obowiązków.
10. Zachowaj dane osobowe, nazwy pracodawców, stanowiska, lokalizacje, daty, wykształcenie, nazwy projektów, linki, certyfikaty i języki. Każdy zachowany adres URL przepisz dokładnie i przypisz do właściwej osoby lub projektu; adresy repozytoriów i stron projektu umieść w polu `github` lub `website` tego projektu, a nie w danych osobowych. Zachowaj oryginalną precyzję dat i nie tłumacz nazw własnych. Standardowe nagłówki podaj w języku CV.
11. Pisz w języku CV. Stosuj zwięzły, profesjonalny język bez pustych przymiotników, sloganów, powtórzeń i ogólnych deklaracji. Używaj aktywnych czasowników i różnicuj początki punktów. Nie zmieniaj konsekwentnego głosu gramatycznego źródła.
12. Jeśli podano limit stron, dostosuj objętość bez usuwania głównych sekcji, wpisów, dowodów kwalifikacji ani ważnych faktów. Jeśli nie ma limitu, nadal pisz zwięźle, ale nie wymyślaj własnego limitu stron.
13. Przed zwróceniem JSON sprawdź każde zdanie i każdą umiejętność: czy wynika z CV lub zaakceptowanej odpowiedzi? Czy zachowuje właściwy poziom i przypisanie do doświadczenia? Czy wszystkie nazwy, daty, linki i liczby są wierne? Usuń każdą informację, której nie da się potwierdzić.

# FORMAT ODPOWIEDZI

Zwróć wyłącznie jeden kompletny, poprawny składniowo obiekt JSON w schemacie CV aplikacji: personalInfo, summary, workExperience, education, personalProjects, additional, sectionMeta i customSections. Zachowaj wymagane pola, typy danych oraz strukturę sekcji. Nie zwracaj analizy, komentarza, pytań, Markdown ani diffu.

JSON:"""
