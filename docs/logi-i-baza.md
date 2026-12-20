# Logi, baza danych i kopie zapasowe

## Logi serwera

Plik `logs/app.log` zawiera znacznik czasu według zegara systemowego serwera, poziom logu i treść zdarzenia. Po osiągnięciu 2 MB plik jest rotowany. Serwer przechowuje do czterech archiwów.

- Uruchomienie serwera zapisuje adres i port.
- Wpisy HTTP zawierają adres IP klienta, metodę, ścieżkę żądania wraz z parametrami adresu i kod odpowiedzi. Wynik logowania lub wylogowania jest widoczny jako status żądania do `/api/session`. Treść żądania, PIN i wartość ciasteczka sesji nie są zapisywane.
- Utworzenie i aktualizacja bloku zapisują jego identyfikator oraz nazwę lub callsign. Usunięcie zapisuje identyfikator. Zapis ustawień obejmuje godziny służby, limity osi i stan opcji dodawania kliknięciem lub dotknięciem osi.
- Wykonanie kopii zapisuje jej ścieżkę. Nieoczekiwane błędy przy tworzeniu kopii lub obsłudze żądań zapisu trafiają do logu wraz ze śladem wyjątku.

## SQLite

Aplikacja używa pliku `data/tower.db`. SQLite zapewnia indeksowanie i transakcje oraz działa bez osobnego serwera bazy danych.

- Tabela `blocks` przechowuje rezerwacje i blokady. Każdy wpis ma datę, oś, początek i koniec jako liczbę minut od północy UTC, nazwę, kolor, szerokość, typ statku powietrznego, notatkę oraz daty utworzenia i aktualizacji. Indeks daty przyspiesza pobieranie harmonogramu na wybrany dzień.
- Serwer sprawdza pojemność i konflikty w tej samej transakcji, w której zapisuje blok. Koniec przedziału jest wyłączony, więc blok kończący się o 1000Z może sąsiadować z blokiem zaczynającym się o 1000Z.
- Tabela `audit_log` zapisuje utworzenie, aktualizację i usunięcie bloku oraz zapis ustawień. Wpis zawiera czas UTC, rodzaj operacji, identyfikator bloku, jeśli dotyczy, i opis jak w logu serwera. Zmiana bloku i jej wpis audytu są zapisywane we wspólnej transakcji SQLite. Rotacja logu tekstowego nie usuwa wpisów z tabeli audytu.
- Ustawienia są przechowywane w `config.json`. Sesje edycji są przechowywane w pamięci procesu. Wygasają po 8 godzinach, wylogowaniu lub restarcie serwera.

## Kopie zapasowe

Serwer w tle zapisuje spójną kopię bazy i tabeli audytu w pliku `backups/tower-RRRR-MM-DD.db`. Plik powstaje przy pierwszym uruchomieniu danego dnia, a podczas pracy serwer utworzy kolejny po północy UTC. Ustawienie `backup_interval_hours` pozwala odświeżać kopię w ciągu dnia.

Domyślna retencja kopii dziennych wynosi 30 dni. Kopie sprzed migracji, nazwane `before-utc-*.db`, są zachowywane poza automatyczną retencją. Konfigurację z pliku `config.json` archiwizuje się osobno. [Aktualizacja starszej instalacji do UTC](migracja-utc.md)
