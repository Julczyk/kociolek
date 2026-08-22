# Kociołek — oś czasu operacji lotniczych

Lekka lokalna aplikacja webowa dla wieży lotniska. Pokazuje niezależne osie IFR Approaches i VFR Traffic Patterns, pozwala rezerwować bloki lotu oraz sygnalizować globalne blokady operacyjne.

## Wymagania

- Python 3.10 lub nowszy z modułem `sqlite3` (na Raspberry Pi zwykle wystarczą pakiety `python3` i `python3-sqlite3`),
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
- Kliknięcie pustego miejsca otwiera formularz nowego bloku; kliknięcie bloku otwiera jego edycję.
- Bloki standardowe należą do jednej osi. Blok z opcją „Globalna blokada” jest czerwony i blokuje obie osie.
- Czerwona linia `TERAZ` pokazuje czas lokalny tylko dla bieżącego dnia.

## Konfiguracja

Najważniejsze pola `config.json`:

| Pole | Znaczenie | Wartość domyślna |
|---|---|---|
| `server.host` / `server.port` | adres nasłuchiwania | `0.0.0.0:8080` |
| `timezone` | strefa dla bieżącego czasu | `Europe/Warsaw` |
| `opening_hours.start/end` | godziny dostępności osi | `06:00–22:00` |
| `capacity.ifr/vfr` | maksymalna liczba równoległych bloków | `2 / 3` |
| `edit_pin` | PIN trybu edycji | `1234` w przykładzie |
| `backup_retention_days` | retencja kopii SQLite | `30` |

Godziny, pojemności i kolory można zmienić w panelu `Opcje` po wejściu w tryb edycji. Zmiana godzin dotyczy walidacji nowych i edytowanych bloków.

## Dane, kopie i logi

SQLite jest użyte jako główny magazyn, ponieważ zapewnia transakcje, indeksowanie, prostą kopię pojedynczego pliku i nie wymaga osobnego serwera. JSON byłby prostszy do ręcznej edycji, ale gorzej radziłby sobie z równoczesnymi zmianami, zapytaniami i integralnością danych; dlatego JSON służy tu tylko do konfiguracji.

Kopia `backups/tower-RRRR-MM-DD.db` jest tworzona automatycznie przy obsłudze żądań, najwyżej raz dziennie. Kopie starsze niż skonfigurowana retencja są usuwane. Operacje CRUD i zmiany konfiguracji są zapisywane w tabeli `audit_log`, a błędy i zdarzenia serwera w `logs/app.log`.

## Testy

```bash
python3 -m unittest discover -s tests -v
```

Testy nie wymagają instalowania dodatkowych bibliotek.
