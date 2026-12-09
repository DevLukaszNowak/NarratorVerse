# Szybki start z NarratorVerse 0.4.0

Instrukcja dotyczy przygotowywanej wersji 0.4.0. [Aktualnie dostępne wydanie 0.3.0](https://github.com/DevLukaszNowak/NarratorVerse/releases/tag/v0.3.0)

Potrzebujesz Linuksa x86_64 i Flatpaka. Do odczytu napisów potrzebny jest działający portal udostępniania ekranu. Rozpoznawanie mowy z gry korzysta z jej strumienia audio przez PipeWire z interfejsem PulseAudio.

## Instalacja

1. Pobierz `NarratorVerse-0.4.0-x86_64.flatpak` i pasujący plik `.sha256` do jednego katalogu. [Wydania na GitHubie](https://github.com/DevLukaszNowak/NarratorVerse/releases)
2. Jeśli używasz Flatpaka po raz pierwszy, dodaj Flathuba. Flatpak pobierze stamtąd środowisko GNOME Platform 49.

   ```sh
   flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
   ```

3. Otwórz terminal w katalogu z pobranymi plikami. Zainstaluj paczkę po sprawdzeniu sumy.

   ```sh
   sha256sum -c NarratorVerse-0.4.0-x86_64.flatpak.sha256 &&
   flatpak install --user --or-update --bundle ./NarratorVerse-0.4.0-x86_64.flatpak &&
   flatpak run io.github.DevVoidPL.NarratorVerse//beta
   ```

   Paczka jest pełna. Gałąź Flatpaka nadal nazywa się `beta`, dzięki czemu aktualizacja trafia do tej samej instalacji użytkownika.

## Sprawdź głos

Otwórz **Szybki odczyt**, wybierz Piper i głos Voidek. Wpisz po polsku „To jest próba lektora” i kliknij **Czytaj**. Pliki potrzebne do tej próby są w paczce.

## Czytaj napisy z gry

1. W **Modelach** pobierz wybrany model OCR. Do polskich napisów wybierz polski Tesseract lub RapidOCR. Potem włącz napisy w grze i otwórz zakładkę **OCR**. Na początek zostaw Pipera. Wybierz **Polski (bez tłumaczenia)** lub **Angielski → polski**.
2. Ustaw rodzaj źródła na **Okno** lub **Ekran**. Zapisz profil, kliknij **Wybierz źródło** i zatwierdź udostępnianie w oknie systemowym.
3. Kliknij **Wybierz obszar napisów**. Zaznacz tyle miejsca, żeby zmieściły się wszystkie wiersze dialogu. Zatwierdź obszar i kliknij **Rozpocznij czytanie**.

Dla gry z hiszpańskimi napisami wybierz **Hiszpański → polski**. W **Modelach** doinstaluj Argos ES→EN. Do rozpoznawania tekstu użyj RapidOCR albo doinstaluj hiszpańskie dane dla Tesseracta.

## Tłumacz dialogi z dźwięku

W **Modelach** zainstaluj **Wspólne środowisko ASR (CPU)** i jeden model, **Whisper Small** lub **Parakeet v3**. Uruchom grę i poczekaj na dźwięk. W **ASR** odśwież listę gier, wybierz aplikację, strumień audio, model i język gry, a potem kliknij **Rozpocznij**. Włącz **Czytaj tłumaczenie**, żeby usłyszeć lektora. Dla hiszpańskiego doinstaluj Argos ES→EN.

ASR jest w wersji alfa. Muzyka i efekty mogą utrudnić rozpoznawanie. Jeśli gra ma napisy i zależy Ci na krótszym opóźnieniu, zacznij od OCR.

Eksperymentalny lektor dwugłosowy w ASR dobiera głos do fragmentu mowy. Wybierz dwa głosy tego samego silnika i zainstaluj komponent doboru głosu w Modelach. Przy niepewnym dopasowaniu ASR używa wybranego głosu domyślnego.

## Wypróbuj Pocket TTS

W zakładce **Modele** włącz eksperymentalny **Pocket TTS (CPU)**. W **Głosach** wybierz **Głos domyślny** i kliknij **Posłuchaj**. Do czytania wybierz Pocket osobno w OCR, ASR albo Szybkim odczycie.

Własny głos dodasz w **Głosy / Pocket TTS** przez **Importuj głos z WAV**. Podaj nazwę, potwierdź zgodę na użycie nagrania i wybierz WAV PCM od 3 do 30 sekund. Pocket wykorzysta do 10 sekund od początku nagrania. Po przygotowaniu w bibliotece pojawi się stan głosu. Całe przetwarzanie odbywa się na komputerze.

Pocket potrafi nagle zmienić barwę, intonację i głośność. Zdarzają się przekręcone słowa i urwane fragmenty zdań. Gotowy głos brzmi nierówno. [Podaj przykład problemu](https://github.com/DevLukaszNowak/NarratorVerse/issues/5). [Pochodzenie głosu domyślnego](../licenses/Pocket-Polish-6L-NOTICE.md)
