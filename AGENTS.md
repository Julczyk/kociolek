# Instrukcje dla agentów i współpracowników

## Cel projektu

To lokalna aplikacja do planowania bloków lotu na dwóch niezależnych osiach: IFR i VFR. Najważniejsze są czytelność osi, bezpieczna walidacja konfliktów oraz niezawodność na Raspberry Pi.

## Struktura

- `app.py` — serwer HTTP, API, SQLite, walidacja i kopie zapasowe.
- `static/` — interfejs osi czasu.
- `seed_demo.py` — generator danych z ostatnich dwóch tygodni.
- `start.sh` / `demo.sh` — uruchomienie produkcyjne i demonstracyjne.
- `tests/` — testy bez zewnętrznego frameworka.

## Zasady zmian

- Zachowuj brak zewnętrznych zależności, chyba że decyzja zostanie jawnie zatwierdzona.
- Nie zmieniaj bez potrzeby formatu SQLite ani istniejących danych użytkownika.
- Walidację konfliktów wykonuj zawsze po stronie serwera; frontend jest tylko warstwą prezentacji.
- Interwały są półotwarte: blok kończący się o 10:00 nie koliduje z blokiem zaczynającym się o 10:00.
- Zmiany modelu danych muszą mieć migrację kompatybilną ze starszą bazą albo jasną instrukcję aktualizacji.
- Nie wpisuj przykładowego tekstu blokady jako domyślnej wartości formularza.

## Commity i publikacja

- Często zapisuj spójne etapy pracy w małych commitach. Po weryfikacji regularnie wypychaj je do repozytorium zdalnego.

## Komendy kontrolne

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile app.py seed_demo.py
./demo.sh --host 127.0.0.1 --port 18080
```

## Bezpieczeństwo

Domyślnie tryb edycji jest chroniony PIN-em i sesją w pamięci procesu. Instalacja wystawiona poza zaufaną sieć LAN powinna być dodatkowo zabezpieczona firewallem lub reverse proxy z HTTPS.
