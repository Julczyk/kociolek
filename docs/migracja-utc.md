# Aktualizacja starszej instalacji do UTC

Zatrzymaj poprzedni serwer. Zachowaj jego `config.json` i kopię bazy. Przed pierwszym startem sprawdź, czy `timezone` odpowiada strefie, w której wpisywano stare godziny (np. `Europe/Warsaw`). Jeśli operatorzy wpisywali już Zulu, ustaw `UTC`. Starszy interfejs korzystał z zegara urządzenia, więc przy pracy z różnych stref należy sprawdzić dane indywidualnie.

Pierwszy start na niepustej starej bazie tworzy w katalogu kopii plik `before-utc-*.db`. Migracja przelicza daty i godziny z uwzględnieniem czasu letniego. Blok przechodzący przez północ UTC zostaje podzielony na dwa niezależne wpisy. Przy niejednoznacznej lub nieistniejącej godzinie zmiany czasu migracja wycofuje transakcję i wskazuje blok do weryfikacji. Istniejące nazwy i uwagi są zachowane. Dodanie kolumn `width` i `aircraft_type` kończy migrację. Kolejne uruchomienia nie przeliczają czasu ponownie.

Godziny otwarcia zachowują wartości liczbowe i odtąd oznaczają UTC przez cały rok. Sprawdź je w sekcji Ograniczenia w ustawieniach. Starsze bloki poza nowym zakresem pozostają widoczne. Po aktualizacji odśwież strony na wszystkich stanowiskach. Aby wrócić do starszej wersji, zatrzymaj serwer, zachowaj bieżącą bazę i przywróć razem starszy kod, konfigurację i kopię sprzed migracji.
