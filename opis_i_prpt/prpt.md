Utwórz aplikację webową będącą pomocą dla wieży lotniska
Aplikacja ta ma mieć dane funkcjonalności:
dodawanie, edycja, usuwanie (pełen CRUD) bloków lotu na osi czasu.
Dwie

elementy ui:
na górze po lewej: przestawialna (poprzedni/następny dzień, kalendarz, "dziś") data
na górze po prawej: opcje

główne miejsce po środku: oś czasu, dość analogicznie do zrzutu ekranu 152055. 
Główne miejsce na dole: również oś czasu

na osi czasu:
- bloki w różnych (ustawionych) kolorach wyświetlające numer lotu bez najechania
Jednocześnie mogą być dwa bloki na górnej i trzy na dolnej osi czasu. Aplikacja ma zablokować możliwość dodania kolejnego konfliktującego bloku.
Blok domyślnie jest na górze, jeśli nie ma miejsca - jest poniżej niego i tak w dół.
- w dzisiejszym dniu jest (live aktualizowana) czerwona linia pokazująca obecną godzinę (przesuwająca się po osi czasu)

W opcjach można ustawić godziny otwarcia (poza otwarciem jest wyszarzone tło, nie można dodać klocka wykraczającego poza)

Osie czasu:
ma być tak że oś ma być podzielona na dwie części

górna to IFR Approaches
dolna to VFR Traffic Patterns

sloty można rezerwować w jednym i drugim niezależnie
(tj. mogą być w tym czasie jednoczesnie VFR i IFR).
Pojemność chwilowa jednej i drugiej osi powinna być konfigurowalna, ale domyślnie jednocześnie mogą być max 2 IFR i max 3 VFR. Dodaj godziny otwarcia lotniska i limit klocków jednocześnie do konfiguracji.

dwie osie idące równolegle, kilka zajętych klocków.
max 2 jednoczesnie IFR
max 3 jednoczesnie VFR
zajętość IFR nie wpływa na pojemność VFR i vice versa.
Uwzględnij to w szerokościach klocków.

Niech będzie opcja dodać blok czerwony z okoną kłódki na środku i mozliwoscią wyswietlenia tekstu (KOSZENIE TRAWY PRZY PASIE).
Poza tym bloki na osi mogą być w różnych kolorach, daj opcję wybrania jednego z paru kolorów.

Należy zapisywać w jakiś sposób dane. Zaproponuj formy (JSON? SQLite?) - przedstaw wady i zalety pytając o zatwierdzenie.
Niech strona okresowo robi kopię zapasową danych oraz utrzymuje logi.
Całość będzie hostowana na Raspberry Pi, testowana z początku na tej maszynie.

Strona ma się wyświetlać w dwóch trybach: wyświetlania i edycji. Tryb wyświetlania po prostu blokuje/ukrywa elementy UI na przeglądzie osi czasu bez możliwości dodawania/edycji bloków (ale z możliwością zmiany przeglądanego dnia)


Zrób skrypt uruchomieniowy start.sh
Zrób demo z innym skryptem uruchomieniowym, które ma trochę zmockowanych danych do testowania.

Utwórz prostą dokumentację i readme. Ma zawierać m.in.:
- co zainstalować na maszynie, by móc uruchomić
- jak zainstalować
- jak uruchomić
- jak konfigurować
Utwórz AGENTS.md

Zaproponuj Tech stack i sposób przetrzymywania informacji.
Zapisz moje wybory do tych pytań na końcu tego pliku jako część instrukcji (gdyby należało to powtórzyć)


Przetestuj całość, utwórz zbiór danych do testowania (ostatni miesiąc używania).

Utwórz aktualizowany raport z realizacji zadania (co zostało utworzone, co nie)

Utwórz repozytorium git i commituj na nim zmiany.
