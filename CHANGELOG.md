# Historia wydań

## 2.0.0

Wydanie z 24 grudnia 2026.

**VerseOCR**

- Własny silnik odczytu napisów, domyślny w nowych profilach i w profilach z opcją „Tesseract · automatycznie”. Tesseract i RapidOCR zostają do wyboru.
- Śledzi każdy wiersz osobno. Lepiej rozpoznaje krótkie kwestie, takich jak „Ej” czy „Ok”, i rzadziej czyta coś dwa razy.
- Czyta hiszpański bez pobierania danych Tesseracta. Tłumaczenie Argos ES→EN nadal pobierasz w Modelach.
- Gdy napis wychodzi poza bok zaznaczonego obszaru, program sam poszerza odczyt.

**Czytanie**

- Jeśli napis nadal jest widoczny po pauzie, lektor czyta przerwane zdanie od początku.
- Polskie napisy są czytane bez tłumaczenia, nawet gdy tłumaczenie jest włączone.
- Tłumaczenie włącza się i wyłącza jednym polem w OCR.
- Skracanie powtórzeń działa według nowych zasad: „Nie, nie, nie!” brzmi „Nie!”, długa seria najwyżej trzy razy, a zająknięcie jak całe słowo.

## 1.0.0

Wydanie z 24 grudnia 2026.

**VerseTTS**

- Własny silnik mowy, który działa od razu po instalacji, bez internetu i bez karty graficznej. Zastępuje dotychczasowy głos domyślny.
- Głos z nagrania. Program ocenia próbkę, usuwa szum i muzykę, wybiera najlepsze fragmenty i uczy się barwy oraz sposobu mówienia. Potrzebny dodatek pobierzesz w Modelach.
- Osobna licencja, PolyForm Strict 1.0.0. Na filmach i transmisjach z wbudowanym głosem możesz zarabiać. Reszta programu zostaje na MIT.

**Napisy**

- Program sam rozpoznaje język napisów, jeśli tego chcesz.
- Czyta kolorowe słowa w środku zdania, napisy bez obrysu, przygaszone i ciemne na jasnym tle.
- Ostrzega, gdy zaznaczony obszar ucina wiersze.
- Dane Tesseracta dla polskiego i angielskiego są w paczce.
- Rzadziej powtarza kwestie, w których OCR poprawił literę.

**Paczka**

- Piper i Chatterbox są dodatkami z zakładki Modele. Po instalacji program zajmuje około 0,5 GB zamiast 3,4 GB.
- Pocket TTS i Supertonic 3 zostały wycofane. Profile, które z nich korzystały, czytają głosem VerseTTS. Przed zmianą powstaje kopia ustawień, a pliki zostają na dysku, dopóki nie usuniesz ich w Modelach.
- Z Chatterboxa zniknął głos „02”. Zastępuje go głos wbudowany.
- Program działa na GNOME Platform 50. Gałąź Flatpaka zmieniła się z `beta` na `stable`, dlatego przy przejściu ze starszej wersji zajrzyj do [instrukcji aktualizacji](docs/SZYBKI_START.md#aktualizacja-ze-starszej-wersji).

## 0.4.0

- Nowy układ: Start, OCR, ASR, Szybki odczyt, Głosy, Modele i Ustawienia mają osobne zakładki.
- Tłumaczenie z hiszpańskiego w napisach i w mowie.
- Parakeet v3 jako drugi model rozpoznawania mowy.
- Eksperymentalny lektor dwugłosowy, blokada ponownego odczytu i skracanie powtórzeń.
- Import głosu Chatterbox z WAV w zakładce Głosy.

## 0.3.0-beta

Zmiany od publicznego `0.2.0-beta.1`:

- **Lektor z dźwięku gry (ASR, wersja alpha).** Faster Whisper rozpoznaje angielską mowę z wybranego strumienia gry. Aplikacja pokazuje tekst i polskie tłumaczenie, które może przeczytać. Do wyboru są trzy sposoby dzielenia mowy: wcześniejszy podział, szybsza reakcja i dłuższy kontekst.
- **Dwa nowe silniki mowy.** Supertonic 3 działa na CPU i ma głos M5-02 oraz import stylów. Eksperymentalny Chatterbox Multilingual V3 działa na Vulkanie, oferuje głos wbudowany, głos 02 i import głosu z WAV. Piper z Voidkiem pozostaje domyślny. Napisy, dźwięk gry i szybki odczyt mają osobne ustawienia silnika i głosu oraz odsłuch.
- **Przyciszanie gry.** Poprawiono dostęp miksera do strumienia gry w Flatpaku, wybór aktywnego strumienia i przywracanie jego poziomu po zakończeniu lub zatrzymaniu lektora. Zmiana dotyczy tylko wybranego strumienia.
- **Tempo dialogów.** OCR i ASR dostosowują tempo kolejnych kwestii do obciążenia kolejki. Można ustawić maksymalne dodatkowe przyspieszenie i zobaczyć tempo ostatniej odczytanej kwestii. Przyspieszenie nie zmienia wysokości głosu.
- **Napisy i odtwarzanie.** Poprawiono obsługę dopisków i etykiet rozmówców. Naprawiono przedwczesne kończenie odtwarzania, gdy w buforze nadal były próbki. Supertonic generuje mowę w tempie 1×, a zmiana tempa następuje po syntezie.
- **Tłumaczenie.** W zwykłym trybie Argos można wybrać ustawienie Zrównoważone lub Szybkie. QuickMT pozostaje opcją eksperymentalną.
- **Interfejs i pakiet.** Nowa ikona aplikacji. Usunięto z widoku panele diagnostyczne OCR i ASR, zachowując logowanie i komunikaty o błędach. Pełny Flatpak nie wymaga wcześniejszej instalacji NarratorVerse. Modele Supertonic oraz składniki ASR pobiera się w Komponentach.

Znane ograniczenia:

- Lektor z dźwięku gry jest w wersji alpha. Ma duże opóźnienie, a muzyka i efekty gry obniżają trafność rozpoznawania ([#3](https://github.com/DevLukaszNowak/NarratorVerse/issues/3)).
- Lektor może czasami dwa razy przeczytać ten sam dialog ([#4](https://github.com/DevLukaszNowak/NarratorVerse/issues/4)).
- Szybka seria kwestii może przepełnić kolejkę.
- Brzmienie głosów wymaga dalszej pracy. Chatterbox potrzebuje sprzętowego Vulkan i pozostaje eksperymentalny.

Przyciszanie i adaptacyjne tempo sprawdzono w GTA V na Fedorze z Piperem i Supertonic 3 CPU.

## 0.2.0-beta.1

Eksperymentalne tłumaczenie QuickMT, poprawka filtrowania powtarzających się napisów i pakiet Flatpak.

## 0.1.0

Pierwsze publiczne wydanie lektora napisów z interfejsem po polsku.
