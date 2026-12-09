<img src="data/icons/128x128.png" width="96" height="96" alt="Logo NarratorVerse">

# NarratorVerse

Polski lektor do gier na Linuksie. Zaznaczasz miejsce, w którym pojawiają się napisy, a program czyta je po polsku. Może też tłumaczyć angielskie napisy na bieżąco. W grach bez napisów możesz spróbować lektora z dźwięku gry.

[Pobierz Flatpak 0.3.0](https://github.com/DevLukaszNowak/NarratorVerse/releases/tag/v0.3.0) · [Instrukcja instalacji](https://devlukasznowak.github.io/NarratorVerse/pobieranie.html) · [Strona projektu](https://devlukasznowak.github.io/NarratorVerse/)

![Ekran startowy NarratorVerse 0.4.0](site/assets/interfejs-start.webp)

*Podgląd interfejsu 0.4.0. Poniższe kroki dotyczą dostępnej paczki 0.3.0.*

## Instalacja na Linuksie

Potrzebujesz Linuksa x86_64 i Flatpaka. Aplikacja korzysta z GNOME Platform 49. Jeśli brakuje Ci Flathuba, dodaj go przed instalacją.

```sh
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
```

Z wydania 0.3.0 pobierz plik `NarratorVerse-0.3.0-beta-x86_64.flatpak` i plik z sumą SHA-256. Otwórz terminal w katalogu pobierania.

```sh
sha256sum -c NarratorVerse-0.3.0-beta-x86_64.flatpak.sha256
flatpak install --user ./NarratorVerse-0.3.0-beta-x86_64.flatpak
flatpak run io.github.DevVoidPL.NarratorVerse//beta
```

## Pierwsza gra z lektorem

1. Włącz napisy w grze. W NarratorVerse otwórz **Lektor** i ustaw język napisów.
2. Kliknij **Wybierz źródło**. W oknie systemowym wskaż okno gry lub ekran.
3. W podglądzie zaznacz obszar z napisami. Wystarczy fragment pod dialogami. Uruchom odczyt.

Na początek wystarczy Piper z głosem Voidek. Sam głos możesz sprawdzić w **Szybkim odczycie**. Wklej zdanie i odtwórz je bez uruchamiania gry.

## Lektor z dźwięku gry

W zakładce **Komponenty** pobierz Faster Whisper i model Whisper Small. Włącz dźwięk gry, otwórz **Lektor z dźwięku gry** i wybierz jej strumień. W 0.3.0 ten tryb rozpoznaje angielską mowę i tłumaczy ją na polski. Jest w wersji alfa. Muzyka i efekty potrafią zagłuszyć dialog, a tekst pojawia się z opóźnieniem.

## Głos i głośność

W profilu ustawisz głos, tempo i głośność lektora. Możesz też wskazać strumień gry do przyciszenia na czas czytania. Wybór okna do rozpoznawania napisów i wybór strumienia audio to dwa osobne ustawienia.

Supertonic 3 doinstalujesz w **Komponentach**. Chatterbox jest eksperymentalny i wymaga sprzętowego Vulkanu. Po pobraniu potrzebnych składników rozpoznawanie, tłumaczenie i synteza działają na komputerze.

## Problemy i licencja

Jeśli zgłaszasz błąd, podaj wersję aplikacji, dystrybucję, nazwę gry i kroki potrzebne do powtórzenia problemu. Kod NarratorVerse jest na licencji MIT. Głosy, modele i zależności mają osobne warunki.

[Zgłoś problem](https://github.com/DevLukaszNowak/NarratorVerse/issues) · [Historia wydań](CHANGELOG.md) · [Licencje](licenses/)
