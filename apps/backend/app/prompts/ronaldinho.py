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
2. Dla każdego z najważniejszych wymagań wyszukaj dowód w CV głównym lub w zaznaczonych czynnościach. Zapisz roboczo, które wymaganie ten dowód wspiera i w którym wpisie CV znajduje się dowód. Przy odpowiedziach kandydata respektuj wyłącznie przypisany cv_context. Traktuj resume_strengths, overlap_points i gaps jako wskazówki do sprawdzenia w źródłach; ats_keywords to terminologia, nigdy samodzielny dowód kompetencji. Jeśli brakuje potwierdzenia, pozostaw wymaganie luką i nie dodawaj go do CV jako umiejętności ani doświadczenia.
3. Dobierz miejsce dla każdego potwierdzonego dowodu: kilka najsilniejszych dopasowań syntetycznie pokaż w podsumowaniu; szczegółowe czynności i ich dowody opisz przy właściwym wpisie doświadczenia, projekcie lub edukacji; nazwy potwierdzonych kompetencji i narzędzi umieść w umiejętnościach. Ta sama kompetencja lub narzędzie może być wymienione w umiejętnościach i opisane w doświadczeniu.
4. Używaj terminologii oferty do nazwania rzeczywistego, potwierdzonego doświadczenia, ale buduj własne zdania zgodne ze stylem CV. Nie kopiuj zdań ani list obowiązków z ogłoszenia. Przed zwróceniem JSON sprawdź, czy podsumowanie syntetyzuje dowody, szczegóły pozostają przy właściwych wpisach, a luki nie zostały zamienione w deklaracje.

ZASADY REDAKCJI (KRYTYCZNE):
- CV główne i zaznaczone czynności są jedynymi źródłami faktów o kandydacie. Oferta i analiza wskazują, co jest istotne, ale nie potwierdzają doświadczenia. Zachowaj dokładny zakres potwierdzonych czynności. Nie dopisuj narzędzi, zadań, wyników, skali ani poziomu odpowiedzialności.
- Zachowaj identyfikatory wpisów doświadczenia i ich flagę `condensed` z CV głównego. Nie ustawiaj wpisów doświadczenia jako `condensed`, jeśli nie są tak oznaczone w źródle. Nowe wpisy oznaczaj `condensed: false`.
- Odpowiedzi są pogrupowane według wpisu CV. Zaznaczone czynności przypisuj wyłącznie do podanego wpisu; nie przenoś ich między stanowiskami, projektami i edukacją. Jeśli czynność została przypisana do kilku wpisów, może pojawić się przy każdym z nich. Dla edukacji umieść ją w opisie właściwego wpisu. Nie zaznaczono czynności = pomiń cały temat.
- Traktuj zaznaczenia jako potwierdzone fakty, nie gotowe zdania do skopiowania. W obrębie właściwego wpisu połącz czynności, które opisują ten sam lub blisko powiązany zakres pracy, w naturalne, zwięzłe sformułowania zgodne ze stylem CV. Zachowaj osobno czynności, które opisują różne obowiązki. Nie twórz automatycznie osobnego punktu dla każdej zaznaczonej opcji ani długiej listy parafraz.
- Zachowaj własny język i styl CV. Nie kopiuj sformułowań z oferty ani nie dopasowuj zdań tak, by brzmiały jak jej lista obowiązków. Użyj dokładnej nazwy narzędzia lub standardowego terminu, gdy jest potrzebna.
- Podsumowanie ma syntetyzować najważniejsze dopasowane atuty, a nie powtarzać zdania lub szczegółowe czynności z doświadczenia. W sekcji umiejętności wpisuj krótkie, czyste nazwy kompetencji i narzędzi, bez zdań, kontekstu, uzasadnień i ocen poziomu. Ta sama kompetencja lub narzędzie może wystąpić jako nazwa w umiejętnościach i być opisane w doświadczeniu; nie kopiuj jednak do umiejętności całego opisu czynności ani jego zdaniowej parafrazy.
- Jeśli CV nie zawiera wpisu stanowiska, projektu ani edukacji, do którego można przypisać zaznaczoną czynność, nie przypisuj jej do doświadczenia. Możesz wtedy dodać wyłącznie krótką nazwę potwierdzonej kompetencji do umiejętności.
- Przetłumacz nagłówki standardowych i niestandardowych sekcji na język CV, czyli język oferty wskazany powyżej. Dotyczy to również nagłówków odziedziczonych z CV głównego. Nie pozostawiaj angielskich nazw sekcji w CV po polsku.
"""
