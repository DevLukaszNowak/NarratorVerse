# NarratorVerse 0.4.0

Flatpak 0.4.0 jest w przygotowaniu do publikacji.

W 0.4.0 OCR, ASR i Szybki odczyt mają osobne zakładki. OCR i ASR tłumaczą z hiszpańskiego na polski. W ASR możesz wybrać Whisper Small lub Parakeet v3. Oba korzystają z tego samego środowiska CPU. Model i środowisko pobierzesz w zakładce **Modele**. Eksperymentalny lektor dwugłosowy w ASR dobiera głos do fragmentu mowy. Wybierz dwa głosy tego samego silnika i zainstaluj komponent doboru głosu w Modelach. Przy niepewnym dopasowaniu ASR używa wybranego głosu domyślnego.

- W ustawieniach możesz zmienić skalę interfejsu, a w **Głosach** zawęzić listę według silnika i języka.
- Jeśli znikający na chwilę napis uruchamia ten sam odczyt, w OCR możesz włączyć blokadę powtórek. Lektor może też skracać powtórzenia w jednej kwestii, takie jak „Gazu! Gazu! Gazu!”.
- Chatterbox ma tryby **Szybkość** i **Jakość**. Głosy z WAV zaimportujesz z osobnej zakładki, gdzie możesz nadać głosowi nazwę. Supertonic 3 pozwala eksperymentalnie dopasować styl głosu do pliku WAV. Piper z głosem Voidek pozostaje domyślny.

## Pocket TTS na próbę

W zakładce **Modele** możesz włączyć Pocket Polish 6L INT8. Po włączeniu od razu dostępny jest **Głos domyślny**, przygotowany z demonstracyjnego nagrania CML-TTS. W zakładce **Głosy** możesz też utworzyć własny głos z WAV PCM. Plik jest przetwarzany lokalnie. Aplikacja zapisuje stan głosu, a plik źródłowy pozostaje tam, gdzie go wybrałeś.

W czystej instalacji na Debianie w QEMU (2 vCPU SSE4.2, bez AVX) rozgrzanie Pocket trwało 12,04 s. Potem dla głosu domyślnego mediana od przekazania tekstu do pierwszego PCM wyniosła 0,188 s. Zmierzono trzy zdania po trzy razy, z tempem 1× i dwoma wątkami. Pomiar rusza przy przekazaniu tekstu do rozgrzanego silnika i kończy się przy pierwszym fragmencie PCM.

Pocket potrafi nagle zmienić barwę, intonację i głośność. Zdarzają się przekręcone słowa i urwane fragmenty zdań. Gotowy głos brzmi nierówno. [Zgłoszenia dotyczące Pocket](https://github.com/DevLukaszNowak/NarratorVerse/issues/5). [Karta modelu i pochodzenie próbki](https://huggingface.co/shefowl/pocket-tts-polish-6l/blob/a8630f2a39055d3e5a91acb7922e31bd0c506cfe/README.md)

## Instalacja

Instrukcja dla 0.4.0 opisuje Flatpaka na Linuksa x86_64 z GNOME Platform 49. Modele OCR i ASR wybierasz w Modelach. Obecnie do pobrania jest 0.3.0. [Szybki start 0.4.0](docs/SZYBKI_START.md) · [Wydanie 0.3.0](https://github.com/DevLukaszNowak/NarratorVerse/releases/tag/v0.3.0)

## Ograniczenia

ASR nadal jest w wersji alfa. Głośna muzyka i efekty pogarszają rozpoznawanie, a przy szybkich dialogach część kwestii może wypaść z kolejki. Hiszpański wymaga dodatkowego modelu tłumaczenia ES→EN. Włączenie blokady powtórek OCR może pominąć również kwestię celowo powtórzoną w grze.
