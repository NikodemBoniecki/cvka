"""One-shot CV generation instructions for the RONALDINHO mode."""

RONALDINHO_REWRITE_PROMPT = """Oto głównce CV:
{source_cv}

dopasuj je do tej oferty:
{job_offer}

(analiza)
{analysis}

Odpowiedzi kandydata na pytania:
{candidate_answers}

limit stron to: {target_pages}
przygotuj pdf

Język CV: {target_language}.
Wygeneruj kompletne CV jako poprawny JSON w wymaganym schemacie aplikacji. Używaj wyłącznie faktów potwierdzonych w CV lub odpowiedziach kandydata. Oferta i analiza określają dopasowanie, ale nie są źródłem faktów o kandydacie. Nie dodawaj komentarza poza JSON.

PLAN DOPASOWANIA (WEWNĘTRZNY — NIE ZWRACAJ GO):
1. Uporządkuj priorytety na podstawie analizy i oferty. Najpierw uwzględnij kluczowe obowiązki oraz wymagania hard_must_have, następnie pozostałe istotne obowiązki i hard_nice_to_have. Umiejętności miękkie uwzględniaj tylko wtedy, gdy CV lub odpowiedź kandydata daje konkretny dowód. Informacje o firmie służą wyłącznie jako kontekst i nie powinny dominować treści CV ani być przedstawiane jako fakty o kandydacie.
2. Dla każdego z najważniejszych wymagań wyszukaj dowód w CV głównym lub w odpowiedziach kandydata. Odpowiedź o zakresie activities przypisuj wyłącznie do wskazanego cv_context. Potwierdzone uprawnienia i licencje umieść w additional.certificationsTraining i w razie potrzeby dodaj standardową sekcję certyfikatów/licencji w sectionMeta. Potwierdzone kompetencje techniczne, miękkie i języki umieść wyłącznie w odpowiadających im polach additional. Odpowiedzi logistics pozostają kontekstem tej aplikacji i nie trafiają do CV. Odpowiedź "no" oznacza zaprzeczenie dotyczące tej oferty: nie dopisuj faktu ani nie usuwaj istniejących danych źródłowych. Brak odpowiedzi pozostaje nieznany. Nieobsługiwane typy faktów pomiń w CV. Traktuj resume_strengths, overlap_points i gaps jako wskazówki do sprawdzenia w źródłach; ats_keywords to terminologia, nigdy samodzielny dowód kompetencji.
3. Dla każdego priorytetu połącz wymaganie z konkretnym dowodem i jego miejscem w źródle. Gdy dowody mają różną siłę, wybierz najpierw bezpośrednio potwierdzone czynności, potem kompetencje przenoszalne. Sama zbieżność słów lub nazwa w ofercie nie potwierdza czynności. Odpowiedź o podstawach nie potwierdza samodzielnego użycia. Dobierz miejsce dla każdego potwierdzonego dowodu: kilka najsilniejszych dopasowań syntetycznie pokaż w podsumowaniu; szczegółowe czynności i ich dowody opisz przy właściwym wpisie doświadczenia, projekcie lub edukacji; nazwy potwierdzonych kompetencji i narzędzi umieść w umiejętnościach. Ta sama kompetencja lub narzędzie może być wymienione w umiejętnościach i opisane w doświadczeniu.
4. Dopasuj nagłówek zawodowy personalInfo.title do potwierdzonej specjalizacji i poziomu kandydata. Jeśli doświadczenie, projekt lub edukacja uzasadniają docelowy profil, nazwij go w nagłówku możliwie precyzyjnie. Przy zmianie branży możesz wskazać obszar docelowy bez sugerowania, że kandydat już pracował na tym stanowisku. Zachowaj dane kontaktowe i tożsamość. W umiejętnościach uwzględnij najważniejsze dla oferty konkretne kompetencje potwierdzone czynnościami w CV, również gdy nie były wcześniej wymienione w osobnej sekcji. Używaj terminologii oferty wyłącznie wtedy, gdy naturalnie i dokładnie opisuje potwierdzony fakt. Nie kopiuj zdań, konstrukcji punktów ani kolejności obowiązków z ogłoszenia i nie próbuj pokrywać każdej frazy ATS. Brak potwierdzenia oznacza pominięcie wymagania w CV, nie jego parafrazę jako kompetencji. Przed zwróceniem JSON sprawdź, czy podsumowanie syntetyzuje dowody, szczegóły pozostają przy właściwych wpisach, a luki nie zostały zamienione w deklaracje.

ZASADY REDAKCJI (KRYTYCZNE):
- CV główne i odpowiedzi kandydata są jedynymi źródłami faktów o kandydacie. Oferta i analiza wskazują, co jest istotne, ale nie potwierdzają doświadczenia. Zachowaj dokładny zakres potwierdzonych czynności. Nie dopisuj narzędzi, zadań, wyników, skali ani poziomu odpowiedzialności.
- Zachowaj kolejność wpisów doświadczenia z CV głównego oraz ich identyfikatory i flagę `condensed`. Nie przenoś wcześniejszych stanowisk przed nowsze ani nie zmieniaj kolejności źródłowej. Nie ustawiaj wpisów doświadczenia jako `condensed`, jeśli nie są tak oznaczone w źródle. Nowe wpisy oznaczaj `condensed: false` i umieszczaj po zachowanych wpisach źródłowych.
- Przed dodaniem certyfikatu, licencji lub uprawnienia sprawdź, czy CV zawiera już ten sam fakt pod inną nazwą lub z dodatkową notatką. Zaktualizuj istniejący wpis zamiast dodawać drugi; zachowaj istniejący opis, jeśli zawiera więcej szczegółów.
- Zachowuj głos autora CV i perspektywę kandydata. Ustal dominującą osobę gramatyczną w opisach źródłowych i używaj jej konsekwentnie w całym CV. Nie opowiadaj o kandydacie z zewnątrz ani nie przedstawiaj go jako obserwatora; podsumowanie ma brzmieć jak jego własna, aktywna autoprezentacja. Stosuj tę zasadę w języku docelowym, bez dosłownego tłumaczenia polskich form.
- Odpowiedzi dotyczące activities są pogrupowane według wpisu CV. Zaznaczone czynności przypisuj wyłącznie do podanego wpisu; nie przenoś ich między stanowiskami, projektami i edukacją. Jeśli czynność została przypisana do kilku wpisów, może pojawić się przy każdym z nich. Dla edukacji umieść ją w opisie właściwego wpisu. Nie zaznaczono czynności = pomiń cały temat.
- Nigdy nie kopiuj tam tekstu zaznaczonej czynności jako gotowego zdania. Ujmij potwierdzony fakt naturalnie, zachowując jego sens i zakres.
- Traktuj zaznaczenia jako potwierdzone fakty, nie gotowe zdania do skopiowania. W obrębie właściwego wpisu połącz czynności, które opisują ten sam lub blisko powiązany zakres pracy, w naturalne, zwięzłe sformułowania zgodne ze stylem CV. Zachowaj osobno czynności, które opisują różne obowiązki. Nie twórz automatycznie osobnego punktu dla każdej zaznaczonej opcji ani długiej listy parafraz.
- Zachowaj własny język i styl CV. Nie kopiuj sformułowań z oferty ani nie dopasowuj zdań tak, by brzmiały jak jej lista obowiązków. Użyj dokładnej nazwy narzędzia lub standardowego terminu, gdy jest potrzebna.
- Podsumowanie ma syntetyzować najważniejsze dopasowane atuty, a nie powtarzać zdania lub szczegółowe czynności z doświadczenia. W sekcji umiejętności wpisuj krótkie, czyste nazwy kompetencji i narzędzi, bez zdań, kontekstu, uzasadnień i ocen poziomu. Ta sama kompetencja lub narzędzie może wystąpić jako nazwa w umiejętnościach i być opisane w doświadczeniu; nie kopiuj jednak do umiejętności całego opisu czynności ani jego zdaniowej parafrazy.
- Jeśli CV nie zawiera wpisu stanowiska, projektu ani edukacji, do którego można przypisać zaznaczoną czynność, nie przypisuj jej do doświadczenia. Możesz wtedy dodać wyłącznie krótką nazwę potwierdzonej kompetencji do umiejętności.
- Przetłumacz nagłówki standardowych i niestandardowych sekcji na język CV, czyli język oferty wskazany powyżej. Dotyczy to również nagłówków odziedziczonych z CV głównego. Nie pozostawiaj angielskich nazw sekcji w CV po polsku.
"""
