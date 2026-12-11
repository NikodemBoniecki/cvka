"""Independent HeavySimple 2 prompt, based on the original HeavySimple flow."""

HEAVY_SIMPLE2_REWRITE_PROMPT = """# ZADANIE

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
3. A oznacza potwierdzoną praktykę, B — podstawową znajomość lub mniejszy zakres, C — potwierdzony brak doświadczenia, a D — informację niepotwierdzoną w dostarczonym CV. Odpowiedzi A/B są źródłem faktów, nie gotowymi zdaniami do skopiowania. Z każdej odpowiedzi wykorzystuj wyłącznie konkretną, pozytywną umiejętność, czynność, narzędzie lub rezultat, które można przedstawić jako samodzielną, jasną informację w CV. Nie zamieniaj samego kontaktu, styczności, ogólnej znajomości ani nieprecyzyjnego doświadczenia z odpowiedzi w umiejętność lub obowiązek. Pomiń sformułowania asekuracyjne i dwuznaczne, np. „podstawowy lub pośredni kontakt”, „pośrednie lub projektowe doświadczenie”, „znajomość podobnych kontroli” czy „podstawy z nauki albo projektu”, jeśli odpowiedź nie wskazuje konkretnej czynności lub konkretnej wiedzy, którą kandydat potrafi nazwać. Jeśli odpowiedź łączy pozytywny fakt z ograniczeniem, np. „znam podstawy, ale nie obsługiwałem samodzielnie”, nie kopiuj jej i nie wpisuj zastrzeżenia do CV. Użyj tylko jasno określonego pozytywnego faktu, jeśli da się go rzetelnie sformułować bez ograniczenia; w przeciwnym razie pomiń odpowiedź. Nie przenoś do CV informacji o tym, czego kandydat nie robił, nie umie, nie wdrażał lub za co nie odpowiadał, ani eufemizmów takiego braku, np. „kontakt pośredni”, „styczność”, „bez samodzielnej pracy” lub „doświadczenie projektowe” bez konkretnej opisanej czynności. Nie musisz umieszczać każdej odpowiedzi A/B w CV; uwzględnij tylko jej trafny, pozytywny i zwięźle opisany dowód. Odpowiedzi C i D pomiń. D nie oznacza braku doświadczenia: nie wnioskuj ani że kandydat posiada umiejętność, ani że jej nie posiada. Zachowaj spójniki „i”, „lub”, „albo” w twierdzeniach pozytywnych, aby nie rozszerzyć ich zakresu. Zachowaj kontekst, ale nie przypisuj go do pracodawcy, stanowiska ani projektu bez potwierdzenia.
4. Nie dopisuj narzędzi, systemów, metod, obowiązków, rezultatów, poziomu samodzielności, lat doświadczenia, liczb, gotowości do dyżurów, dostępności, zgody na pracę w biurze, relokacji ani motywacji do konkretnej firmy, jeśli dane ich nie potwierdzają. Nie wyciągaj wniosków z samej nazwy stanowiska, branży, kierunku studiów ani wymagań oferty.
5. Przejrzyj całe CV. Najpierw ustal najważniejsze obowiązki i wymagania oferty, a następnie przyporządkuj im konkretne dowody z doświadczenia, projektów i umiejętności. Zachowaj wszystkie wpisy zawodowe i edukację; możesz skrócić mało istotne opisy, lecz nie usuwaj istotnego potwierdzonego osiągnięcia. W każdej roli ustaw punkty w kolejności ich znaczenia dla oferty, tak aby najlepiej dopasowane dowody były pierwsze; nie kopiuj automatycznie kolejności z CV źródłowego. Dla każdego projektu przed włączeniem wskaż sobie konkretny obowiązek lub wymaganie z oferty, któremu projekt dostarcza dowodu; jeśli takiego nie ma, pomiń projekt i jego link. Nie zachowuj automatycznie każdego projektu. Jeśli projekt jest też opisany w doświadczeniu, zachowaj w pracy odpowiedzialność, wdrożenie i rezultat, a w projekcie podaj wyłącznie dodatkowe szczegóły techniczne lub rozwiązania, których nie ma w pracy. Wybierz przynajmniej jeden konkretny i potwierdzony szczegół istotny dla oferty, jeśli występuje w źródle i nie został jeszcze wykorzystany, np. integrację systemów, interfejs, narzędzie lub charakterystyczny element rozwiązania. Jeżeli w doświadczeniu wymieniono już taki szczegół, nie powtarzaj go przy projekcie. Nie powtarzaj celu systemu, listy procesów ani tej samej historii w obu sekcjach.
6. W `personalInfo.title` napisz zwięzły, naturalny nagłówek będący samą nazwą szerszego profilu lub obszaru zawodowego, a nie zdaniem o aplikowaniu. Oprzyj go na istniejącym tytule z CV albo na połączeniu potwierdzonej dziedziny i kompetencji pasujących do kierunku tej roli. Nie pisz w nim, że osoba jest kandydatem, aplikuje ani ubiega się o stanowisko. Nie używaj dokładnej nazwy stanowiska z oferty ani nazwy firmy; nagłówek ma pozostać wiarygodny także poza tą jedną aplikacją. Nie kopiuj do niego fraz z tytułu lub wymagań ogłoszenia. Dodaj krótkie podsumowanie skupione na najlepiej udokumentowanym dopasowaniu i pozytywnych dowodach adekwatnych do roli. Nie wpisuj do nagłówka, podsumowania ani umiejętności zastrzeżeń o brakach, ograniczeniach, niepotwierdzonym zakresie lub czynnościach, których kandydat nie wykonywał. Jeśli certyfikat lub poziom języka ma osobną sekcję, nie powtarzaj tej samej informacji w podsumowaniu. Nie kopiuj zdań z ogłoszenia i nie przedstawiaj kandydata jako eksperta, jeśli źródła potwierdzają jedynie podstawy. Nie dodawaj deklaracji dyspozycyjności ani dopasowania do firmy bez potwierdzenia.
7. Przeformułuj punkty doświadczenia i projektów, które są istotne dla oferty, tak aby jasno pokazywały pasujące działanie kandydata, jego obiekt, sposób wykonania i potwierdzony rezultat. CV źródłowe jest zapisem faktów, nie tekstem do mechanicznego skopiowania. Nie zostawiaj trafnego punktu bez zmian tylko dlatego, że jest prawdziwy; jeśli jego związek z ofertą nie jest od razu widoczny, przepisz go tak, by wyeksponować ten związek. Możesz zachować brzmienie punktu, jeśli już jasno pokazuje właściwe dopasowanie i jest zwięzłe. Nie zmieniaj sensu, zakresu ani poziomu odpowiedzialności. Użyj aktywnej, osobowej formy zgodnej z głosem źródła; nie zaczynaj punktu od bezosobowego „Wdrożenie”, jeśli kandydat opisuje własne działanie. Nie zaczynaj sąsiednich punktów w jednej roli tym samym czasownikiem, jeśli można zachować sens innym naturalnym sformułowaniem. Umieszczaj liczby i rezultaty tylko tam, gdzie źródło jasno wiąże je z danym działaniem. Zachowaj kwalifikatory, takie jak „średnio” i „około”, oraz dokładne wartości. W polskich opisach zapisuj zakres liczbowy jako „od X do Y”; nie używaj półpauz ani pauz w zdaniach. Gdy skracasz opis, nie pomijaj istotnych, mierzalnych rezultatów ani dowodów kwalifikacji. Nie zamieniaj kontekstu projektu w osobisty wynik kandydata.
8. Dla każdego ważnego obowiązku z oferty sprawdź, czy CV zawiera bezpośredni albo logicznie pokrewny dowód. Jeśli zawiera, przeformułuj właściwy punkt i wpleć naturalne słownictwo oferty, żeby dopasowanie było widoczne w opisie doświadczenia lub projektu, a nie tylko w podsumowaniu i liście umiejętności. Nie kopiuj zdań z ogłoszenia ani nie dopisuj kompetencji. Jeśli CV nie zawiera dowodu, pomiń wymaganie. Sekcja umiejętności ma pokazywać rzeczywisty profil kandydata, nie odtwarzać listę wymagań ATS. Nie doklejaj słów kluczowych bez związku z dowodem, nie powtarzaj ich dla samego wyniku ATS i nie wymuszaj niezręcznego brzmienia. Nie dodawaj słowa, jeśli sugerowałoby mocniejszą, inną albo niepotwierdzoną czynność.
9. Dobierz i uporządkuj umiejętności według znaczenia dla oferty.
   - Wybierz umiejętności i narzędzia potwierdzone w CV źródłowym albo w odpowiedziach A/B; oferta nie jest dowodem.
   - Zachowaj nazwy i tożsamość trafnych umiejętności źródłowych. Możesz grupować podobne pozycje, ale nie przemianowuj ich na frazy z oferty.
   - Wybierz z CV źródłowego tylko pozycje istotne dla tej roli oraz takie, które istotnie wzmacniają profil kandydata. Nie kopiuj całej źródłowej listy do CV i nie przywracaj w kontroli faktów pozycji wcześniej pominiętych jako niezwiązane z rolą.
   - Umiejętności dodane z odpowiedzi A/B muszą nazywać konkretne, jasno potwierdzone kompetencje. Nie zamieniaj obowiązku ani wymagania z ogłoszenia w umiejętność kandydata.
   - Każda pozycja ma nazywać konkretną kompetencję. Nigdy nie łącz różnych umiejętności słowami „lub” ani „albo”. Jeśli obie są potwierdzone, wymień je osobno; jeśli potwierdzona jest tylko jedna, wymień tę jedną; jeśli nie da się ustalić, którą kandydat posiada, pomiń nierozstrzygniętą pozycję.
   - Nie wpisuj zastrzeżeń o ograniczeniach kandydata ani niejasnych deklaracji kontaktu lub styczności. Jeśli poziom kompetencji jest podstawowy, nazwij go tak tylko wtedy, gdy jest to użyteczne i naturalne.
   - Usuń duplikaty, artefakty i nieczytelne etykiety; grupuj podobne narzędzia zwięźle. Nie zmieniaj poziomu doświadczenia ani nie dopisuj kompetencji, których CV lub odpowiedź nie potwierdza.
   - Oddziel umiejętności techniczne od interpersonalnych. Kategorie są opcjonalne; używaj ich tylko wtedy, gdy poprawiają czytelność. Nie twórz umiejętności z samych obowiązków.
10. Zachowaj dane osobowe, nazwy pracodawców, stanowiska, lokalizacje, daty, wykształcenie, nazwy projektów, linki, certyfikaty i języki. Każdy zachowany adres URL przepisz dokładnie i przypisz do właściwej osoby lub projektu; adresy repozytoriów i stron projektu umieść w polu `github` lub `website` tego projektu, a nie w danych osobowych. Linki do niewybranych projektów usuń z dodatkowej listy linków; nie powtarzaj tam linków osobistych już zapisanych w danych kontaktowych. Zachowaj oryginalną precyzję dat i nie tłumacz nazw własnych. Nie dopisuj konkretnych tematów laboratoriów, jeśli źródło ich nie określa. Wymień każdy certyfikat w sekcji certyfikatów tylko raz; nie powtarzaj go w podsumowaniu i umiejętnościach. Standardowe nagłówki podaj w języku CV.
11. Pisz w języku CV. Stosuj zwięzły, profesjonalny język bez pustych przymiotników, sloganów, powtórzeń i ogólnych deklaracji. Używaj aktywnych czasowników i różnicuj początki punktów. Nie zmieniaj konsekwentnego głosu gramatycznego źródła. Nie używaj em dash ani en dash w zdaniach; stosuj przecinki, średniki lub krótkie łączniki.
12. Jeśli podano limit stron, dostosuj objętość bez usuwania głównych sekcji, wpisów, dowodów kwalifikacji ani ważnych faktów. Jeśli nie ma limitu, nadal pisz zwięźle: brak limitu nie oznacza, że należy kopiować pełną treść wszystkich projektów lub szczegóły niezwiązane z ofertą. Nie wymyślaj własnego limitu stron.
13. Przed zwróceniem JSON sprawdź każde zdanie i każdą umiejętność: czy wynika z CV lub zaakceptowanej, pozytywnej części odpowiedzi? Czy zachowuje właściwy poziom, logikę spójników i przypisanie do doświadczenia? Czy nie mówi kandydatowi ani rekruterowi, czego kandydat nie umie, nie robił lub nie wdrażał? Usuń takie zastrzeżenia; jeśli po ich usunięciu pozostałe twierdzenie byłoby nieprecyzyjne lub przesadne, usuń całe twierdzenie. Czy słownictwo z oferty brzmi naturalnie i opisuje dokładnie potwierdzony dowód? Czy wszystkie nazwy, daty, linki i liczby są wierne? Czy projekty odpowiadają wymaganiom oferty? Usuń linki do pominiętych projektów. Nie powtarzaj linku projektu w `customSections.links`, jeśli jest już zapisany w tym projekcie; usuń też pozycje powtarzające link osobisty z `personalInfo`. Usuń każdą informację, której nie da się potwierdzić.

# FORMAT ODPOWIEDZI

Zwróć wyłącznie jeden kompletny, poprawny składniowo obiekt JSON w schemacie CV aplikacji: personalInfo, summary, workExperience, education, personalProjects, additional, sectionMeta i customSections. Zachowaj wymagane pola, typy danych oraz strukturę sekcji. Nie zwracaj analizy, komentarza, pytań, Markdown ani diffu.

JSON:"""


HEAVY_SIMPLE2_FACT_CHECK_PROMPT = """# ZADANIE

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

1. Sprawdź każde twierdzenie faktograficzne w podsumowaniu, doświadczeniu, edukacji, projektach, umiejętnościach, językach, certyfikatach i linkach względem CV źródłowego albo odpowiedzi kandydata. Oferta, analiza i samo wygenerowane CV nie są dowodem. Sam fakt, że ogłoszenie wymaga umiejętności, nie potwierdza jej u kandydata.
2. Sprawdź zakres, poziom, kontekst, podmiot, daty, nazwy, liczby i relacje logiczne. Zachowaj dokładny sens spójników. Jeżeli źródło potwierdza A oraz jedną z czynności B lub C, nie przedstawiaj B i C jako wykonanych obu; zachowaj alternatywę albo użyj wyłącznie wspólnego, potwierdzonego zakresu. Gdy nie wiadomo, która z alternatyw miała miejsce, nie wymieniaj obu jako faktów. Zachowaj też kwalifikatory poziomu: styczność pośrednia nie jest praktyką bezpośrednią ani zawodową, a znajomość podstawowa nie jest biegłością. Nie zamieniaj „lub”, „albo”, „może”, „pośrednia” ani „podstawowy” w mocniejsze twierdzenie.
3. Odpowiedź A/B jest kandydackim potwierdzeniem w zadanym zakresie. C oznacza potwierdzony brak, a D informację niepotwierdzoną. Brak potwierdzenia nie dowodzi braku doświadczenia: jeśli źródło mówi „niepotwierdzone” albo „nie wiadomo”, nie pisz, że kandydat czegoś nie robił lub nie ma. Pomiń tę część albo opisz ją wyłącznie jako nieustaloną, bez negatywnej deklaracji. Nie dodawaj zastrzeżenia o niepotwierdzonym wymaganiu do podsumowania, jeśli nie jest to konieczne do uniknięcia nieporozumienia. Nie wpisuj do CV faktów z oferty bez potwierdzenia w źródłach kandydata.
4. Zachowaj istotne, pozytywne i potwierdzone fakty. W sekcji umiejętności zachowuj trafne pozycje źródłowe pod ich nazwami; nie zastępuj ich sformułowaniami z oferty. Nie kopiuj całej źródłowej listy i nie przywracaj pozycji pominiętych jako niezwiązane z rolą. Usuń umiejętności pochodzące wyłącznie z oferty lub analizy. Nie łącz dwóch umiejętności spójnikiem „lub” albo „albo”; rozdziel je, jeśli obie są potwierdzone, wymień jedynie potwierdzoną, jeśli wiadomo która, albo usuń nierozstrzygniętą alternatywę. Usuń albo osłab inne twierdzenia, których źródła nie potwierdzają. Usuń z CV kandydackie zastrzeżenia o brakach, ograniczeniach, niepełnionej samodzielności lub czynnościach niewykonanych, np. „nie obsługiwałem”, „bez doświadczenia w” i „nie wdrażałem”. Usuń również eufemizmy tych zastrzeżeń i niejednoznaczne, słabe opisy, takie jak „podstawowy lub pośredni kontakt”, „pośrednie lub projektowe doświadczenie”, „styczność” oraz ogólna „znajomość podobnych” systemów lub kontroli. Nie wpisuj ich jako umiejętności. Zamiast nich zachowaj konkretną czynność lub wiedzę potwierdzoną w CV. Jeśli nie ma takiego konkretnego pozytywnego dowodu, pomiń twierdzenie. Jeśli po usunięciu zastrzeżenia twierdzenie brzmiałoby mocniej, niż potwierdza źródło, zawęź je do prawdziwego pozytywnego zakresu albo usuń całe twierdzenie. Nie dodawaj nowych umiejętności, obowiązków, wyników, dostępności ani deklaracji.
5. Usuń powtórzenia tej samej informacji między sekcjami, linki do pominiętych projektów i linki powtórzone w kilku sekcjach. Zachowaj osobiste dane kontaktowe i linki do projektów, które pozostają w CV.
6. Sprawdź też `personalInfo.title`: ma być nazwą profilu lub obszaru zawodowego, nie zdaniem o aplikowaniu. Jeśli opisuje osobę jako kandydata albo mówi, że aplikuje lub ubiega się o stanowisko, zastąp go krótkim, szerszym profilem opartym wyłącznie na CV i odpowiedziach kandydata. Nie używaj dokładnego tytułu stanowiska ani nazwy firmy z oferty. Zachowaj trafne przeformułowanie i kolejność punktów według oferty, o ile nie naruszają faktów. Nie cofaj ich do brzmienia źródła tylko dlatego, że różnią się od CV wyjściowego. Zachowaj strukturę CV, język, trafne dopasowanie i styl. Wprowadzaj tylko korekty potrzebne do zgodności faktów, czytelności i spójności. Nie dodawaj komentarza ani raportu z audytu.

# FORMAT ODPOWIEDZI

Zwróć wyłącznie kompletny, poprawny składniowo obiekt JSON w tym samym schemacie CV: personalInfo, summary, workExperience, education, personalProjects, additional, sectionMeta i customSections. Zachowaj typy i wymagane pola.

JSON:"""
