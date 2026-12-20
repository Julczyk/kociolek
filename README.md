# Kociołek — oś czasu operacji lotniczych

Lekka lokalna aplikacja webowa dla wieży lotniska. Pokazuje niezależne osie IFR Approaches i VFR Traffic Patterns, pozwala rezerwować bloki lotu oraz sygnalizować blokady częściowe i globalne.

## Wymagania

- Python 3.10 lub nowszy z modułem `sqlite3` oraz systemowa baza stref czasowych `tzdata` do migracji,
- przeglądarka w tej samej sieci LAN,
- opcjonalnie Git do aktualizacji instalacji.

Aplikacja nie wymaga Node.js, npm, Flask ani innych paczek zewnętrznych.

## Instalacja

```bash
git clone <adres-repozytorium> wieza
cd wieza
chmod +x start.sh demo.sh
cp config.example.json config.json
```

Przed pierwszym uruchomieniem zmień `edit_pin` w `config.json`.

## Aktualizacja starszej instalacji do UTC

Zatrzymaj poprzedni serwer. Zachowaj jego `config.json` i kopię bazy. Przed pierwszym startem sprawdź, czy `timezone` odpowiada strefie, w której wpisywano stare godziny (np. `Europe/Warsaw`). Jeśli operatorzy wpisywali już Zulu, ustaw `UTC`. Starszy interfejs korzystał z zegara urządzenia, więc przy pracy z różnych stref należy sprawdzić dane indywidualnie.

Pierwszy start na niepustej starej bazie tworzy w katalogu kopii plik `before-utc-*.db`. Migracja przelicza daty i godziny z uwzględnieniem czasu letniego. Blok przechodzący przez północ UTC zostaje podzielony na dwa niezależne wpisy. Przy niejednoznacznej lub nieistniejącej godzinie zmiany czasu migracja wycofuje transakcję i wskazuje blok do weryfikacji. Istniejące nazwy i uwagi są zachowane. Dodanie kolumn `width` i `aircraft_type` kończy migrację. Kolejne uruchomienia nie przeliczają czasu ponownie.

Godziny otwarcia zachowują wartości liczbowe i odtąd oznaczają UTC przez cały rok. Sprawdź je w zakładce Ograniczenia. Starsze bloki poza nowym zakresem pozostają widoczne. Po aktualizacji odśwież strony na wszystkich stanowiskach. Aby wrócić do starszej wersji, zatrzymaj serwer, zachowaj bieżącą bazę i przywróć razem starszy kod, konfigurację i kopię sprzed migracji.

## Uruchomienie

```bash
./start.sh
```

Domyślnie serwer nasłuchuje na `0.0.0.0:8080`, więc aplikacja jest dostępna pod `http://<adres-Raspberry-Pi>:8080`. Host i port można nadpisać:

```bash
./start.sh --host 127.0.0.1 --port 8080
```

Pierwsze uruchomienie utworzy `config.json`, katalog bazy, logów i kopii zapasowych.

## Tryb demo

```bash
./demo.sh
```

Demo używa oddzielnych danych w `demo-data/`, PIN-u `1234` i tworzy powtarzalny zbiór z każdego dnia ostatnich dwóch tygodni. Nie modyfikuje produkcyjnej bazy `data/tower.db`.

## Obsługa

- Tryb wyświetlania jest aktywny po wejściu na stronę. Można zmieniać dzień, ale nie można zapisywać danych.
- Przycisk `Włącz edycję` pyta o PIN z konfiguracji.
- W edycji kliknięcie osi wybiera kwadrans zawierający wskazaną minutę. Przycisk „Dodaj” proponuje pierwszy kwadrans od otwarcia. Kliknięcie bloku pokazuje szczegóły, a po zalogowaniu umożliwia edycję.
- Widoczna karta pobiera harmonogram i ustawienia co 30 sekund. Po błędzie pozostawia poprzedni widok z ostrzeżeniem. Sesja edycji wygasa po 8 godzinach.
- Daty, godziny służby, linia TERAZ i wybór Dziś korzystają z UTC. Dzień obejmuje 0000Z–2400Z. Koniec bloku może przypadać na początek kolejnego.
- Lot IFR lub VFR zajmuje jedno miejsce. Callsign ma do 10 znaków (litery A–Z, cyfry i myślnik). Opcjonalny A/C Type ma do 6 liter lub cyfr. Uwagi mają do 255 znaków.
- W kategorii Blokada podaj nazwę do 10 znaków, wybierz IFR lub VFR i liczbę zajętych miejsc. Opcja Globalna zamyka obie osie. Czerwony kolor jest zarezerwowany dla blokad.
- Przybliżanie działa przez Shift lub Ctrl z kółkiem myszy, gest dwoma palcami albo przyciski − i +. Strzałki przesuwają widok o połowę jego szerokości. „Cały dzień” zeruje zoom. Na małych ekranach można przewijać oś.
- Pięć nieudanych logowań z jednego adresu IP w ciągu minuty czasowo blokuje kolejne próby. Przed wdrożeniem zmień domyślny PIN. Poza zaufaną siecią LAN użyj dodatkowej ochrony i HTTPS.

## Konfiguracja

Najważniejsze pola `config.json`:

| Pole | Znaczenie | Wartość domyślna |
|---|---|---|
| `server.host` / `server.port` | adres nasłuchiwania | `0.0.0.0:8080` |
| `timezone` | strefa źródłowa wyłącznie przy migracji | `UTC` |
| `opening_hours.start/end` | godziny dostępności osi w UTC | `06:00–22:00` |
| `capacity.ifr/vfr` | maksymalna liczba równoległych bloków | `2 / 3` |
| `edit_pin` | PIN trybu edycji | `1234` w przykładzie |
| `backup_retention_days` | retencja kopii SQLite | `30` |

Paletę kolorów ustawia się w pliku konfiguracji. Godziny i pojemności można zmienić w zakładce `Ograniczenia` po wejściu w tryb edycji. Zmiana godzin dotyczy walidacji nowych i edytowanych bloków.

## Dane, kopie i logi

SQLite jest użyte jako główny magazyn, ponieważ zapewnia transakcje, indeksowanie, prostą kopię pojedynczego pliku i nie wymaga osobnego serwera. JSON byłby prostszy do ręcznej edycji, ale gorzej radziłby sobie z równoczesnymi zmianami, zapytaniami i integralnością danych; dlatego JSON służy tu tylko do konfiguracji.

Kopia `backups/tower-RRRR-MM-DD.db` jest tworzona w tle przy pierwszym uruchomieniu danego dnia oraz po północy UTC. Parametr `backup_interval_hours` (domyślnie 24) pozwala częściej odświeżać plik dzienny. Kopie sprzed migracji nie podlegają automatycznej retencji. Kopie starsze niż skonfigurowana retencja są usuwane. Operacje CRUD i zmiany konfiguracji są zapisywane w tabeli `audit_log`, a błędy i zdarzenia serwera w `logs/app.log` z rotacją do czterech archiwów.

## Testy

```bash
python3 -m unittest discover -s tests -v
```

Testy nie wymagają instalowania dodatkowych bibliotek.
