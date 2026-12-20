# Kociołek — raport z 20.12.2026

Wdrożenie obejmuje draft z 18 grudnia, trzy zestawy poprawek i uzgodnione rozszerzenia. Aplikacja używa standardowej biblioteki Pythona, SQLite, HTML, CSS i JavaScript.

## Realizacja

| Obszar | Działanie |
|---|---|
| Kalendarz | Widok domyślny z osią na całą szerokość, nawigacją po dniach, polską datą, przyciskiem Dziś i linią TERAZ. Zakres dnia to 0000Z–2400Z. |
| Ustawienia | Koło zębate otwiera wspólne godziny służby ATC, limity IFR/VFR i opcję dodawania kliknięciem lub dotknięciem osi. Opcja jest domyślnie wyłączona. Podgląd bez PIN-u, zmiany po zalogowaniu. |
| Rezerwacje | Panel boczny, kategorie IFR, VFR, Blokada. W edycji przycisk Dodaj blok pod osią proponuje pierwszy kwadrans służby, a kliknięcie wolnej osi wybiera kwadrans, jeśli pozwalają na to ustawienia. Dostępne są szczegóły, edycja i potwierdzanie usunięcia. |
| Formularze | Callsign do 10 znaków z myślnikiem, opcjonalny A/C Type do 6 znaków, nazwa blokady do 10 znaków ze spacją lub myślnikiem, uwagi do 255 znaków z interpunkcją. |
| Pojemność | Domyślnie 2 IFR i 3 VFR. Blokady mogą zająć od jednego miejsca do całej osi lub globalnie obie osie. Serwer sumuje szerokości w półotwartych przedziałach. |
| Widok | Kolory, znaki wodne, oddzielone osie, zoom do 16×, dynamiczne linie co 15, 5 lub 1 minutę, strzałki o pół widoku. Rezerwacje nadal co 15 minut. |
| Dane | Jednorazowa migracja starszej bazy do UTC z kopią, dzienne kopie w tle, rotacja logów i audyt. Procedura aktualizacji w README. [Logi, baza danych i kopie zapasowe](docs/logi-i-baza.md) |
| Demo | Oddzielna baza z 88 blokami z dziś i poprzednich 14 dni, w tym częściowe i globalne blokady. |

## Zmiany po przeglądzie kodu

- Walidacja i zapis w transakcji SQLite zapobiegają przekroczeniu pojemności przez równoległe żądania. CRUD i audyt korzystają ze wspólnej transakcji. Połączenia są zamykane.
- Formularz przesyła wersję wpisu. Serwer odrzuca nadpisanie lub usunięcie zmienionego wpisu. Starsi klienci API bez wersji nie korzystają z tej ochrony.
- Osobne sesje, wylogowanie po stronie serwera, maskowany PIN i limit prób logowania.
- Wspólny zegar odświeża harmonogram co 30 sekund. Interfejs odrzuca spóźnione odpowiedzi dla poprzedniego dnia i ostrzega o utracie synchronizacji.

## Weryfikacja po trzecim zestawie poprawek

- Przeszło 21 testów Pythona. Dodano sprawdzenie domyślnej wartości w starszej konfiguracji, trwałości po ponownym wczytaniu, odrzucania niepoprawnych wartości i zachowania walidacji konfliktów.
- W Firefoksie przy szerokościach 375, 768, 1440 i 2560 px kontener osi zajmował całą szerokość okna. Na mniejszych ekranach przewija się zawartość osi. W edycji przycisk Dodaj blok ma wysokość 48 px i znajduje się pod osią.
- Przetestowano podgląd, logowanie i wylogowanie, dodawanie przyciskiem, włączanie i wyłączanie kliknięcia oraz zachowanie opcji po odświeżeniu.
- Formularz zapisuje tylko zmienione grupy ustawień. W teście dwóch stanowisk przełączenie klikania zachowało limity zmienione przez innego operatora. Jednoczesny zapis tej samej grupy nadal rozstrzyga ostatni zapis.

## Weryfikacja pierwotnego wdrożenia

- 17 testów jednostkowych, kompilacja Pythona i test migracji na kopii lokalnej bazy z sześcioma wpisami, również po ponownym uruchomieniu.
- Test HTTP na tymczasowym demo obejmował sesję, konfigurację, zapis, konflikty, zmianę szerokości, usunięcie, wylogowanie i limit PIN-u.
- Firefox 1366 × 768 z danymi demo i symulowanym API. Sprawdzono szczegóły, formularz, kwadrans, zoom przyciskiem, ustawienia oraz dostępność 2400Z.

## Ograniczenia i dalsze testy

- Jeśli wolne miejsca są rozdzielone innym lotem, jedna blokada jest widoczna w kilku rzędach. Kliknięcie każdej części otwiera tę samą rezerwację.
- Przy pełnym dniu krótkie bloki mogą mieć ucięte nazwy. Pełny tekst jest widoczny w szczegółach i po powiększeniu.
- Zmiana limitów nie usuwa wcześniejszych rezerwacji. Przy przekroczeniu nowego limitu oś pokazuje dodatkowe zajęte rzędy.
- Pozostają testy gestów na fizycznym tablecie, długotrwałej pracy i odtworzenia kopii na docelowym Raspberry Pi.
