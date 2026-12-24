# Szybki start

Potrzebujesz Linuksa x86_64, Flatpaka i działającego portalu udostępniania ekranu. Portal jest w standardowej instalacji GNOME i KDE.

## Instalacja

Masz już wersję 0.4.0 lub starszą? Przejdź do [aktualizacji](#aktualizacja-ze-starszej-wersji).

1. Pobierz `NarratorVerse-2.0.0-x86_64.flatpak` i `NarratorVerse-2.0.0-x86_64.flatpak.sha256` do jednego katalogu. [Najnowsze wydanie](https://github.com/DevLukaszNowak/NarratorVerse/releases/latest)
2. Otwórz terminal w tym katalogu.

   ```sh
   flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
   sha256sum -c NarratorVerse-2.0.0-x86_64.flatpak.sha256 &&
   flatpak install --user --or-update --bundle ./NarratorVerse-2.0.0-x86_64.flatpak &&
   flatpak run io.github.DevVoidPL.NarratorVerse
   ```

   Flatpak dociągnie środowisko GNOME Platform 50, jeśli go nie masz.

## Sprawdź głos

Otwórz **Szybki odczyt**, wpisz zdanie po polsku i kliknij **Czytaj**. Działa to od razu po instalacji, bez internetu.

## Czytaj napisy z gry

1. Włącz napisy w grze i otwórz zakładkę **OCR**. Wybierz język napisów. **Rozpoznaj automatycznie** ustala go po pierwszych kwestiach.
2. Kliknij **Wybierz źródło** i zatwierdź okno gry lub ekran w oknie systemowym.
3. Kliknij **Wybierz obszar napisów**. Zostaw miejsce na najdłuższy dialog, zwykle dwa lub trzy wiersze na całą szerokość napisów. Jeśli obszar okaże się za mały, program o tym powie.
4. Kliknij **Rozpocznij czytanie**.

Hiszpańskie napisy wymagają pobrania w **Modelach** tłumaczenia Argos ES→EN. Jeśli zamiast VerseOCR wybierzesz Tesseract, doinstaluj też jego dane hiszpańskie.

## Tłumacz dialogi z dźwięku

W **Modelach** zainstaluj **Wspólne środowisko ASR (CPU)** i jeden model, **Whisper Small** lub **Parakeet v3**. Uruchom grę, w **ASR** wybierz jej strumień audio i kliknij **Rozpocznij**. Ten tryb jest w wersji alfa. Muzyka i efekty utrudniają rozpoznawanie, więc przy grach z napisami lepiej sprawdzi się OCR.

## Dwóch lektorów

W ASR program może dobierać głos lektora do głosu postaci. Pobierz w **Modelach** składnik doboru głosu, włącz lektora dwugłosowego i wskaż głos żeński oraz męski tego samego silnika. Możesz użyć dwóch głosów VerseTTS utworzonych z nagrań. Gdy program nie ma pewności, czyta głosem domyślnym.

## Własny głos

[Jak przygotować próbkę i utworzyć głos](WLASNY_GLOS.md)

## Aktualizacja ze starszej wersji

**Z wersji 1.0.0** przejdziesz na 2.0.0 przez [zwykłą instalację](#instalacja). Zamknij program i zainstaluj paczkę bez usuwania poprzedniej wersji. Profile z opcją „Tesseract · automatycznie” przejdą na VerseOCR. Silnik możesz zmienić w zakładce **OCR**.

### Wersja 0.4.0 i starsze

Te wydania instalowały się w gałęzi Flatpaka `beta`, a od 1.0.0 są w gałęzi `stable`. Usuń więc najpierw starą wersję. Profile, głosy i pobrane modele zostają na dysku.

1. Zamknij NarratorVerse i pobierz pliki najnowszego wydania.
2. Usuń starą wersję, a potem zainstaluj nową:

   ```sh
   flatpak uninstall --user io.github.DevVoidPL.NarratorVerse//beta
   flatpak install --user --bundle ./NarratorVerse-2.0.0-x86_64.flatpak
   ```

   Nie dodawaj opcji `--delete-data`. Jeśli odinstalowujesz program w sklepie GNOME lub KDE, zostaw dane aplikacji.

3. Uruchom program. Przy pierwszym starcie przeniesie ustawienia.

Co się zmienia:

- Profile z wycofanych silników czytają głosem VerseTTS.
- Piper i Chatterbox są teraz dodatkami. Po pobraniu któregoś z nich w **Modelach** profile, które go używały, wracają do dawnych głosów. Własne głosy ONNX i Chatterbox zostają.
- Głosu Chatterbox „02” nie ma już w programie. Zastępuje go głos wbudowany Chatterboxa.
- Kopia dawnych ustawień leży w `~/.var/app/io.github.DevVoidPL.NarratorVerse/config/narratorverse/`, w plikach z dopiskiem `przed-1.0`.
- Pliki po wycofanych silnikach nie znikają same. Możesz je usunąć w **Modelach**. Własne głosy utworzone w tych silnikach zostają na dysku.
