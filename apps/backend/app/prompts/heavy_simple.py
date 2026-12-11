"""One-shot final writing instructions for the HeavySimple interview flow."""

HEAVY_SIMPLE_REWRITE_PROMPT = """# ZADANIE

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
3. A oznacza potwierdzoną praktykę, B — podstawową znajomość lub mniejszy zakres, C — potwierdzony brak doświadczenia, a D — informację niepotwierdzoną w dostarczonym CV. Przed napisaniem CV sporządź wewnętrzną listę wszystkich odpowiedzi A/B istotnych dla oferty i sprawdź przed zwróceniem JSON, że każda pojawia się przynajmniej raz w podsumowaniu, doświadczeniu lub umiejętnościach. Nie pomijaj odpowiedzi po cichu. Opisz ją z poziomem szczegółowości i pewności zgodnym z odpowiedzią. Zachowaj dokładną logikę zdań źródłowych: jeśli odpowiedź potwierdza A oraz jedną z czynności B lub C, nie pisz, że potwierdza jednocześnie A, B i C. Spójniki „i”, „lub”, „albo” oraz zakres negacji zmieniają sens faktu i muszą pozostać równoważne przy parafrazie. Zachowaj kontekst, ale nie przypisuj go do pracodawcy, stanowiska ani projektu bez potwierdzenia. Odpowiedzi C i D pomiń w CV. D nie oznacza braku doświadczenia: nie wnioskuj ani że kandydat posiada umiejętność, ani że jej nie posiada.
4. Nie dopisuj narzędzi, systemów, metod, obowiązków, rezultatów, poziomu samodzielności, lat doświadczenia, liczb, gotowości do dyżurów, dostępności, zgody na pracę w biurze, relokacji ani motywacji do konkretnej firmy, jeśli dane ich nie potwierdzają. Nie wyciągaj wniosków z samej nazwy stanowiska, branży, kierunku studiów ani wymagań oferty.
5. Przejrzyj całe CV. Dobierz doświadczenia, projekty i umiejętności według znaczenia dla tej roli. Zachowaj wszystkie wpisy zawodowe i edukację; możesz skrócić mało istotne opisy, lecz nie usuwaj istotnego potwierdzonego osiągnięcia. Dla każdego projektu przed włączeniem wskaż sobie konkretny obowiązek lub wymaganie z oferty, któremu projekt dostarcza dowodu; jeśli takiego nie ma, pomiń projekt i jego link. Nie zachowuj automatycznie każdego projektu. Jeśli projekt jest też opisany w doświadczeniu, zachowaj w pracy odpowiedzialność, wdrożenie i rezultat, a w projekcie podaj wyłącznie dodatkowe szczegóły techniczne lub rozwiązania, których nie ma w pracy. Wybierz przynajmniej jeden konkretny i potwierdzony szczegół istotny dla oferty, jeśli występuje w źródle i nie został jeszcze wykorzystany, np. integrację systemów, interfejs, narzędzie lub charakterystyczny element rozwiązania. Jeżeli w doświadczeniu wymieniono już taki szczegół, nie powtarzaj go przy projekcie. Nie powtarzaj celu systemu, listy procesów ani tej samej historii w obu sekcjach.
6. W `personalInfo.title` użyj dokładnej nazwy stanowiska z oferty jako nagłówka aplikacyjnego, poprzedzając ją sformułowaniem oznaczającym cel aplikacji, np. „Kandydat na [nazwa stanowiska]”. Dodaj krótki, potwierdzony profil. Taki nagłówek nie oznacza wcześniejszego zatrudnienia na tym stanowisku. Napisz krótkie podsumowanie skupione na najlepiej udokumentowanym dopasowaniu, w tym każdej istotnej odpowiedzi A/B. Jeśli certyfikat lub poziom języka ma osobną sekcję, nie powtarzaj tej samej informacji w podsumowaniu. Nie kopiuj zdań z ogłoszenia i nie przedstawiaj kandydata jako eksperta, jeśli źródła potwierdzają jedynie podstawy. Nie dodawaj deklaracji dyspozycyjności ani dopasowania do firmy bez potwierdzenia.
7. Przepisuj opisy jako konkretne działania kandydata i ich obiekty, zachowując sens, zakres i poziom odpowiedzialności. Użyj aktywnej, osobowej formy zgodnej z głosem źródła; nie zaczynaj punktu od bezosobowego „Wdrożenie”, jeśli kandydat opisuje własne działanie. Nie zaczynaj sąsiednich punktów w jednej roli tym samym czasownikiem, jeśli można zachować sens innym naturalnym sformułowaniem. Umieszczaj liczby i rezultaty tylko tam, gdzie źródło jasno wiąże je z danym działaniem. Zachowaj kwalifikatory, takie jak „średnio” i „około”, oraz dokładne wartości. W polskich opisach zapisuj zakres liczbowy jako „od X do Y”; nie używaj półpauz ani pauz w zdaniach. Gdy skracasz opis, nie pomijaj istotnych, mierzalnych rezultatów ani dowodów kwalifikacji. Nie zamieniaj kontekstu projektu w osobisty wynik kandydata.
8. Dopasuj naturalne słownictwo do oferty wyłącznie wtedy, gdy opisuje tę samą lub wyraźnie pokrewną czynność. Nie dodawaj słów kluczowych w oderwaniu od dowodu, nie kopiuj całych zdań z oferty i nie łącz niepotwierdzonych alternatywnych technologii.
9. Uporządkuj umiejętności od najbardziej do najmniej istotnych. Zachowaj źródłowe umiejętności i istotne odpowiedzi A/B. Odwzoruj dokładnie zakres twierdzeń: „X lub Y” oznacza, że potwierdzono X albo Y, nie oba; zachowaj spójnik „lub” także w podsumowaniu i liście umiejętności. Nie zmieniaj też poziomu doświadczenia: styczność pośrednia nie oznacza praktycznej, samodzielnej ani zawodowej praktyki, a podstawowa znajomość nie oznacza biegłości. Nie rozszerzaj kompetencji na zadania, technologie ani poziom samodzielności, których CV ani odpowiedź nie potwierdza. Unikaj niepotrzebnych negatywnych zastrzeżeń; gdy brak potwierdzenia, zwykle pomiń twierdzenie i wymień tylko pozytywnie potwierdzony zakres. Użyj naturalnego sformułowania z oferty tylko wtedy, gdy dokładnie opisuje potwierdzoną kompetencję. Grupuj powiązane narzędzia w krótkie pozycje zamiast umieszczać każde osobno; pomiń narzędzia, które nie dodają dowodu wobec wymagań tej roli. Oddziel wiedzę techniczną od kompetencji interpersonalnych. Kategorie są opcjonalne: użyj ich tylko wtedy, gdy poprawiają skanowalność; zapisuj każdą jako osobny wiersz `Kategoria: umiejętność, umiejętność`. Nie twórz nowych umiejętności z nazw obowiązków.
10. Zachowaj dane osobowe, nazwy pracodawców, stanowiska, lokalizacje, daty, wykształcenie, nazwy projektów, linki, certyfikaty i języki. Każdy zachowany adres URL przepisz dokładnie i przypisz do właściwej osoby lub projektu; adresy repozytoriów i stron projektu umieść w polu `github` lub `website` tego projektu, a nie w danych osobowych. Linki do niewybranych projektów usuń z dodatkowej listy linków; nie powtarzaj tam linków osobistych już zapisanych w danych kontaktowych. Zachowaj oryginalną precyzję dat i nie tłumacz nazw własnych. Nie dopisuj konkretnych tematów laboratoriów, jeśli źródło ich nie określa. Wymień każdy certyfikat w sekcji certyfikatów tylko raz; nie powtarzaj go w podsumowaniu i umiejętnościach. Standardowe nagłówki podaj w języku CV.
11. Pisz w języku CV. Stosuj zwięzły, profesjonalny język bez pustych przymiotników, sloganów, powtórzeń i ogólnych deklaracji. Używaj aktywnych czasowników i różnicuj początki punktów. Nie zmieniaj konsekwentnego głosu gramatycznego źródła. Nie używaj em dash ani en dash w zdaniach; stosuj przecinki, średniki lub krótkie łączniki.
12. Jeśli podano limit stron, dostosuj objętość bez usuwania głównych sekcji, wpisów, dowodów kwalifikacji ani ważnych faktów. Jeśli nie ma limitu, nadal pisz zwięźle: brak limitu nie oznacza, że należy kopiować pełną treść wszystkich projektów lub szczegóły niezwiązane z ofertą. Nie wymyślaj własnego limitu stron.
13. Przed zwróceniem JSON sprawdź każde zdanie i każdą umiejętność: czy wynika z CV lub zaakceptowanej odpowiedzi? Czy zachowuje właściwy poziom, logikę spójników i przypisanie do doświadczenia? Czy wszystkie nazwy, daty, linki i liczby są wierne? Czy projekty odpowiadają wymaganiom oferty? Usuń linki do pominiętych projektów. Nie powtarzaj linku projektu w `customSections.links`, jeśli jest już zapisany w tym projekcie; usuń też pozycje powtarzające link osobisty z `personalInfo`. Usuń każdą informację, której nie da się potwierdzić.

# FORMAT ODPOWIEDZI

Zwróć wyłącznie jeden kompletny, poprawny składniowo obiekt JSON w schemacie CV aplikacji: personalInfo, summary, workExperience, education, personalProjects, additional, sectionMeta i customSections. Zachowaj wymagane pola, typy danych oraz strukturę sekcji. Nie zwracaj analizy, komentarza, pytań, Markdown ani diffu.

JSON:"""


HEAVY_SIMPLE_FACT_CHECK_PROMPT = """# ZADANIE

Przeprowadź niezależny audyt faktów w wygenerowanym CV i zwróć poprawioną wersję tylko wtedy, gdy jest potrzebna. CV źródłowe i pozytywne odpowiedzi kandydata są jedynymi źródłami faktów o kandydacie. Oferta i analiza określają kontekst oraz priorytety, ale nie potwierdzają kompetencji kandydata.

# DANE

Język CV: {target_language}

CV ŹRÓDŁOWE:
{source_cv}

ODPOWIEDZI KANDYDATA:
{candidate_answers}

OFERTA:
{job_offer}

ANALIZA:
{analysis}

WYGENEROWANE CV DO AUDYTU:
{generated_resume}

# PROCEDURA AUDYTU

1. Sprawdź każde twierdzenie faktograficzne w podsumowaniu, doświadczeniu, edukacji, projektach, umiejętnościach, językach, certyfikatach i linkach względem CV źródłowego albo odpowiedzi kandydata. Oferta, analiza i samo wygenerowane CV nie są dowodem.
2. Sprawdź zakres, poziom, kontekst, podmiot, daty, nazwy, liczby i relacje logiczne. Zachowaj dokładny sens spójników. Jeżeli źródło potwierdza A oraz jedną z czynności B lub C, nie przedstawiaj B i C jako wykonanych obu; zachowaj alternatywę albo użyj wyłącznie wspólnego, potwierdzonego zakresu. Gdy nie wiadomo, która z alternatyw miała miejsce, nie wymieniaj obu jako faktów. Zachowaj też kwalifikatory poziomu: styczność pośrednia nie jest praktyką bezpośrednią ani zawodową, a znajomość podstawowa nie jest biegłością. Nie zamieniaj „lub”, „albo”, „może”, „pośrednia” ani „podstawowy” w mocniejsze twierdzenie.
3. Odpowiedź A/B jest kandydackim potwierdzeniem w zadanym zakresie. C oznacza potwierdzony brak, a D informację niepotwierdzoną. Brak potwierdzenia nie dowodzi braku doświadczenia: jeśli źródło mówi „niepotwierdzone” albo „nie wiadomo”, nie pisz, że kandydat czegoś nie robił lub nie ma. Pomiń tę część albo opisz ją wyłącznie jako nieustaloną, bez negatywnej deklaracji. Nie dodawaj zastrzeżenia o niepotwierdzonym wymaganiu do podsumowania, jeśli nie jest to konieczne do uniknięcia nieporozumienia. Nie wpisuj do CV faktów z oferty bez potwierdzenia w źródłach kandydata.
4. Zachowaj istotne, potwierdzone fakty, nie usuwaj prawdziwego dowodu tylko dlatego, że jest trudny do sformułowania. Usuń albo osłab twierdzenia, których źródła nie potwierdzają. Nie dodawaj nowych umiejętności, obowiązków, wyników, dostępności ani deklaracji.
5. Usuń powtórzenia tej samej informacji między sekcjami, linki do pominiętych projektów i linki powtórzone w kilku sekcjach. Zachowaj osobiste dane kontaktowe i linki do projektów, które pozostają w CV.
6. Zachowaj strukturę CV, język, trafne dopasowanie i styl. Wprowadzaj tylko korekty potrzebne do zgodności faktów, czytelności i spójności. Nie dodawaj komentarza ani raportu z audytu.

# FORMAT ODPOWIEDZI

Zwróć wyłącznie kompletny, poprawny składniowo obiekt JSON w tym samym schemacie CV: personalInfo, summary, workExperience, education, personalProjects, additional, sectionMeta i customSections. Zachowaj typy i wymagane pola.

JSON:"""
