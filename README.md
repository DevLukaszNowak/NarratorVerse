<img src="data/icons/128x128.png" width="96" height="96" alt="Logo NarratorVerse">

# NarratorVerse

Polski lektor do gier i filmów na Linuksie. Zaznaczasz miejsce, w którym pojawiają się napisy, a program czyta je po polsku. Angielskie i hiszpańskie napisy tłumaczy na bieżąco. W grach bez napisów może rozpoznać mowę z dźwięku gry.

[Pobierz](https://github.com/DevLukaszNowak/NarratorVerse/releases/latest) · [Szybki start](docs/SZYBKI_START.md) · [Pytania i odpowiedzi](docs/FAQ.md) · [Strona projektu](https://devlukasznowak.github.io/NarratorVerse/)

![Ekran startowy NarratorVerse](site/assets/interfejs-start.webp)

## VerseTTS

Od wersji 1.0 czyta VerseTTS, silnik mowy zrobiony na potrzeby tego programu. Na Ryzenie 5 3600 zaczyna mówić po około 0,1 sekundy od otrzymania tekstu. Zajmuje jeden wątek procesora i około 200 MB pamięci. Nie potrzebuje karty graficznej ani internetu.

Możesz też nauczyć go głosu z nagrania. Program oczyści próbkę, wybierze z niej najlepsze fragmenty i przejmie z niej tempo, pauzy i intonację. Nagranie nie opuszcza komputera. Zacznij od [poradnika o próbce głosu](docs/WLASNY_GLOS.md).

[Porównanie VerseTTS, Pipera i Chatterboxa](https://devlukasznowak.github.io/NarratorVerse/porownanie.html)

## Instalacja

Potrzebujesz Linuksa x86_64 i Flatpaka. Pobierz plik `.flatpak` z wydania i zainstaluj go w terminalu:

```sh
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user --bundle ./NarratorVerse-1.0.0-x86_64.flatpak
flatpak run io.github.DevVoidPL.NarratorVerse
```

Masz wersję 0.4.0 lub starszą? Najpierw zajrzyj do [instrukcji aktualizacji](docs/SZYBKI_START.md#aktualizacja-ze-starszej-wersji).

## Co potrafi

- Czyta napisy z okna lub ekranu (OCR). Język rozpoznaje sam: polski, angielski albo, po doinstalowaniu danych, hiszpański.
- Tłumaczy na polski na Twoim komputerze. Hiszpański przechodzi przez angielski.
- Rozpoznaje mowę z dźwięku gry (ASR), po angielsku i hiszpańsku. Ten tryb jest w wersji alfa.
- W trybie ASR może czytać dwoma głosami i dobierać je do głosu postaci.
- Przycisza grę na czas czytania i przyspiesza, gdy dialogi się nawarstwiają.
- Czyta wklejony tekst.

Po instalacji bez internetu działają głos VerseTTS, odczyt polskich i angielskich napisów oraz tłumaczenie z angielskiego. Resztę pobierasz w zakładce **Modele** wtedy, gdy jej potrzebujesz. Są tam też Piper dla osób z własnymi głosami ONNX i Chatterbox dla kart graficznych z Vulkanem.

## Licencja

Kod aplikacji jest na licencji MIT. Silnik VerseTTS ma osobną licencję, [PolyForm Strict 1.0.0](verse/README.md#licencja). Prywatnie używasz go za darmo.

**Nagrywasz filmy albo streamujesz?** Możesz zarabiać na materiałach, w których słychać wbudowany głos VerseTTS. Nie musisz pytać ani płacić. Zgoda nie obejmuje głosów utworzonych z nagrania, bo dodatek, który je tworzy, zawiera model na licencji niekomercyjnej. Dokładna treść zgody i licencje pozostałych składników są w pliku [NOTICE](licenses/NOTICE.md).

[Zgłoś problem](https://github.com/DevLukaszNowak/NarratorVerse/issues) · [Historia wydań](CHANGELOG.md)
