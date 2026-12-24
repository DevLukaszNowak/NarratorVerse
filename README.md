<img src="data/icons/128x128.png" width="96" height="96" alt="Logo NarratorVerse">

# NarratorVerse 2.0

Polski lektor do gier i filmów na Linuksie. Zaznaczasz napisy na ekranie, a NarratorVerse czyta je po polsku. Własny silnik **VerseOCR** rozpoznaje tekst, a **VerseTTS** zamienia go w mowę. Oba działają na procesorze. Obraz i dźwięk zostają na Twoim komputerze.

[Pobierz Flatpak 2.0.0 · 229 MB](https://github.com/DevLukaszNowak/NarratorVerse/releases/download/v2.0.0/NarratorVerse-2.0.0-x86_64.flatpak) · [Suma SHA-256](https://github.com/DevLukaszNowak/NarratorVerse/releases/download/v2.0.0/NarratorVerse-2.0.0-x86_64.flatpak.sha256) · [Instrukcja](docs/SZYBKI_START.md) · [FAQ](docs/FAQ.md) · [Strona projektu](https://devlukasznowak.github.io/NarratorVerse/)

## Instalacja i aktualizacja z 1.0.0

Potrzebujesz Linuksa x86_64 i Flatpaka. Pobierz oba pliki powyżej do jednego katalogu i otwórz w nim terminal. Jeśli masz 1.0.0, zamknij program. Profile i głosy zostaną na miejscu. Dla [wersji 0.4.0 i starszych](docs/SZYBKI_START.md#aktualizacja-ze-starszej-wersji) obowiązuje osobna instrukcja.

```sh
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
sha256sum -c NarratorVerse-2.0.0-x86_64.flatpak.sha256 &&
flatpak install --user --or-update --bundle ./NarratorVerse-2.0.0-x86_64.flatpak &&
flatpak run io.github.DevVoidPL.NarratorVerse
```

## Pierwszy dialog

1. Włącz napisy w grze. W zakładce **OCR** kliknij **Wybierz źródło** i wskaż okno gry lub ekran.
2. Kliknij **Wybierz obszar napisów**. Zostaw miejsce na drugi wiersz, ale pomiń nazwy ulic i elementy menu.
3. Kliknij **Rozpocznij czytanie**. Polski i angielski działają od razu. Do tłumaczenia z hiszpańskiego pobierz w **Modelach** Argos ES→EN.

![Wybór źródła obrazu i obszaru napisów w NarratorVerse 2.0](site/assets/interfejs-ocr.webp)

## Co zmienia VerseOCR

Lektor lepiej wychwytuje krótkie „Ej!” i „OK”. Śledzi każdy wiersz osobno, więc kiedy gra dopisuje tekst, rzadziej powtarza początek dialogu. Jeśli napis wystaje poza bok ramki, program poszerza odczyt. Wiersze złożone z samych cyfr nadal pomija.

Po aktualizacji profile z ustawieniem **Tesseract · automatycznie** przechodzą na VerseOCR. Tesseract i RapidOCR nadal możesz wybrać w zakładce **OCR**.

Na dwóch nagraniach VerseOCR nie pominął żadnej całej kwestii. W GTA IV nadal zdarzały się pojedyncze zgubione słowa.

| Nagranie | Pominięte kwestie w 1.0.0 (Tesseract) | Pominięte kwestie w 2.0.0 (VerseOCR) |
|---|---:|---:|
| GTA IV, 143 kwestie po angielsku | 5,5 | 0 |
| GTA V, 144 kwestie po polsku | 4 | 0 |

To średnie na jedno odtworzenie na Ryzenie 5 3600. W innych grach wynik zależy m.in. od czcionki i tła. [Warunki pomiaru i zgubione słowa](https://devlukasznowak.github.io/NarratorVerse/porownanie.html#ocr)

## Głos i dźwięk gry

Wbudowany głos VerseTTS działa offline. Na czas czytania program może przyciszyć grę. Jeśli dialogi czekają w kolejce, lektor przyspiesza, a potem wraca do zwykłego tempa.

Możesz też [przygotować własny głos z nagrania](docs/WLASNY_GLOS.md), wczytać głosy ONNX w Piperze albo pobrać Chatterboxa dla kart z Vulkanem. [Porównanie silników mowy](https://devlukasznowak.github.io/NarratorVerse/porownanie.html#wybor)

Gdy gra nie ma napisów, [tryb ASR](docs/SZYBKI_START.md#tłumacz-dialogi-z-dźwięku) rozpoznaje angielskie i hiszpańskie dialogi z dźwięku. Może dobierać dwa głosy do postaci. To wersja alfa, muzyka i efekty potrafią zagłuszyć rozmowę.

## Licencja

Kod aplikacji jest na licencji MIT. Silnik VerseTTS i modele VerseOCR mają osobną licencję, [PolyForm Strict 1.0.0](verse/README.md#licencja). Prywatnie używasz ich za darmo.

**Nagrywasz filmy albo streamujesz?** Możesz zarabiać na materiałach, w których słychać wbudowany głos VerseTTS. Nie musisz pytać ani płacić. Zgoda nie obejmuje głosów utworzonych z nagrania, bo dodatek, który je tworzy, zawiera model na licencji niekomercyjnej. Dokładna treść zgody i licencje pozostałych składników są w pliku [NOTICE](licenses/NOTICE.md).

[Zgłoś problem](https://github.com/DevLukaszNowak/NarratorVerse/issues) · [Historia wydań](CHANGELOG.md)
