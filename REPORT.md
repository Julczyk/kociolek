# Kociołek — raport z 20.12.2026

Wdrożenie obejmuje draft z 18 grudnia, poprawki z obu plików MD i uzgodnione rozszerzenia. Aplikacja używa standardowej biblioteki Pythona, SQLite, HTML, CSS i JavaScript.

## Realizacja

| Obszar | Działanie |
|---|---|
| Kalendarz | Nawigacja po dniach, polska data, wyróżnienie Dziś, linia TERAZ, UTC od 0000Z do 2400Z. |
| Ograniczenia | Wspólne godziny służby ATC i limity IFR/VFR dla wszystkich dni. Podgląd bez PIN-u, zmiany po zalogowaniu. |
| Rezerwacje | Panel boczny, kategorie IFR, VFR, Blokada. Kliknięcie wolnej osi wybiera kwadrans. Dodaj proponuje pierwszy kwadrans służby. Dostępne są szczegóły, edycja i potwierdzanie usunięcia. |
| Formularze | Callsign do 10 znaków z myślnikiem, opcjonalny A/C Type do 6 znaków, nazwa blokady do 10 znaków ze spacją lub myślnikiem, uwagi do 255 znaków z interpunkcją. |
| Pojemność | Domyślnie 2 IFR i 3 VFR. Blokady mogą zająć od jednego miejsca do całej osi lub globalnie obie osie. Serwer sumuje szerokości w półotwartych przedziałach. |
| Widok | Kolory, znaki wodne, oddzielone osie, zoom do 16×, dynamiczne linie co 15, 5 lub 1 minutę, strzałki o pół widoku. Rezerwacje nadal co 15 minut. |
| Dane | Jednorazowa migracja starszej bazy do UTC z kopią, dzienne kopie w tle, rotacja logów i audyt. Procedura aktualizacji w README. |
| Demo | Oddzielna baza z 88 blokami z dziś i poprzednich 14 dni, w tym częściowe i globalne blokady. |

## Zmiany po przeglądzie kodu

- Walidacja i zapis w transakcji SQLite zapobiegają przekroczeniu pojemności przez równoległe żądania. CRUD i audyt korzystają ze wspólnej transakcji. Połączenia są zamykane.
- Formularz przesyła wersję wpisu. Serwer odrzuca nadpisanie lub usunięcie zmienionego wpisu. Starsi klienci API bez wersji nie korzystają z tej ochrony.
- Osobne sesje, wylogowanie po stronie serwera, maskowany PIN i limit prób logowania.
- Wspólny zegar odświeża harmonogram co 30 sekund. Interfejs odrzuca spóźnione odpowiedzi dla poprzedniego dnia i ostrzega o utracie synchronizacji.

## Weryfikacja

- 17 testów jednostkowych, kompilacja Pythona i test migracji na kopii lokalnej bazy z sześcioma wpisami, również po ponownym uruchomieniu.
- Test HTTP na tymczasowym demo obejmował sesję, konfigurację, zapis, konflikty, zmianę szerokości, usunięcie, wylogowanie i limit PIN-u.
- Firefox 1366 × 768 z danymi demo i symulowanym API. Sprawdzono szczegóły, formularz, kwadrans, zoom przyciskiem, ustawienia oraz dostępność 2400Z.

## Ograniczenia i dalsze testy

- Jeśli wolne miejsca są rozdzielone innym lotem, jedna blokada jest widoczna w kilku rzędach. Kliknięcie każdej części otwiera tę samą rezerwację.
- Przy pełnym dniu krótkie bloki mogą mieć ucięte nazwy. Pełny tekst jest widoczny w szczegółach i po powiększeniu.
- Zmiana limitów nie usuwa wcześniejszych rezerwacji. Przy przekroczeniu nowego limitu oś pokazuje dodatkowe zajęte rzędy.
- Pozostają testy gestów na fizycznym tablecie, długotrwałej pracy i odtworzenia kopii na docelowym Raspberry Pi.
