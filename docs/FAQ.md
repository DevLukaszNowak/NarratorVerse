# Pytania i odpowiedzi

## Czy program działa bez internetu?

Tak. Po instalacji działają bez sieci głos VerseTTS, odczyt napisów oraz tłumaczenie z angielskiego. Internet jest potrzebny do instalacji i do pobrania dodatków z zakładki **Modele**. Obraz, dźwięk, teksty i nagrania głosu zostają na Twoim komputerze.

## Jaki sprzęt jest potrzebny?

Linux x86_64 z Flatpakiem, PipeWire i portalem udostępniania ekranu. Pobierasz 229 MB. Po instalacji program zajmuje około 515 MB, a środowisko GNOME Platform 50 dochodzi osobno, jeśli go nie masz.

| Funkcja | Czego wymaga |
|---|---|
| VerseTTS | jeden wątek procesora, około 200 MB pamięci |
| Napisy i tłumaczenie | procesor |
| Lektor z dźwięku gry (ASR) | mocniejszy procesor, modele z zakładki Modele |
| Tworzenie głosu | procesor z AVX2, 2–3 GB wolnej pamięci, około 2 GB pobierania |
| Piper | procesor |
| Chatterbox | karta graficzna z Vulkanem i około 2 GB wolnej pamięci VRAM, 1,5 GB pobierania |

VerseTTS mierzyliśmy na Ryzenie 5 3600. Na słabszych procesorach czasy będą dłuższe.

## Mam kartę NVIDIA, AMD albo Intel. Czy to ma znaczenie?

Tylko dla Chatterboxa. Resztę liczy procesor. Chatterbox sprawdzaliśmy na Radeonie RX 6600 XT.

## Czy mogę zarabiać na filmach i streamach z lektorem?

Tak, z wbudowanym głosem VerseTTS. Możesz publikować filmy i transmisje, w których go słychać, i zarabiać na nich z reklam, subskrypcji, wpłat i sponsorów. Nie musisz pytać, płacić ani podawać autora. Dokładna treść zgody jest w pliku [NOTICE](../licenses/NOTICE.md).

Zgoda nie obejmuje głosów utworzonych z nagrania. Dodatek, który je tworzy, zawiera model na licencji CC BY-NC 4.0, czyli tylko do użytku niekomercyjnego. Głosy Pipera mają własne warunki. Pamiętaj też o prawach do samej gry i muzyki.

## Czy mogę użyć VerseTTS w swoim programie albo grze?

Bez zgody autora nie. VerseTTS i modele VerseOCR są na licencji PolyForm Strict 1.0.0, która pozwala na użytek niekomercyjny bez zmian i dalszego rozpowszechniania. Reszta kodu NarratorVerse jest na MIT.

## Czym różnią się VerseTTS, Piper i Chatterbox?

VerseTTS jest domyślny i najszybszy, a głos z nagrania tworzysz raz i potem działa na procesorze. Piper czyta gotowymi głosami ONNX. Chatterbox naśladuje głos z kilkunastosekundowego nagrania, ale potrzebuje karty graficznej i odpowiada wolniej. Pomiary są na [stronie porównania](https://devlukasznowak.github.io/NarratorVerse/porownanie.html).

## Czy lektor działa też w filmach?

Tak. Wskaż okno odtwarzacza albo przeglądarki i zaznacz napisy.

## OCR czy ASR?

Jeśli gra ma napisy, użyj OCR. Jest dokładniejszy i szybszy. ASR służy do gier bez napisów, rozpoznaje angielski i hiszpański i jest w wersji alfa.

## Jak zaktualizować program?

Od wersji 1.0.0 pobierasz nową paczkę i instalujesz ją tym samym poleceniem. Przejście z 0.4.0 i starszych opisuje [szybki start](SZYBKI_START.md#aktualizacja-ze-starszej-wersji).

## Jak usunąć program razem z danymi?

`flatpak uninstall --user --delete-data io.github.DevVoidPL.NarratorVerse` kasuje też profile, własne głosy i pobrane modele.

## Znane ograniczenia

- VerseOCR nie czyta wierszy złożonych z samych cyfr.
- Ten sam okrzyk dwa razy pod rząd, bez przerwy między napisami, usłyszysz raz.
- Lektor czyta też inne napisy z zaznaczonego obszaru, na przykład menu, nazwy ulic i podpisy misji. Zaznacz sam obszar dialogów, a na czas menu wstrzymaj czytanie.
- Gdy postacie mówią szybko jedna po drugiej, lektor przyspiesza, ale może pominąć część kwestii.
- Tłumaczenie działa zdanie po zdaniu i czasem gubi krótkie wtrącenia albo rodzaj gramatyczny.
- VerseTTS mówi po polsku. Angielskie nazwy czyta, ale śmiech, krzyk i warczenie brzmią jak czytany tekst.
- Pierwsze odtworzenie dźwięku w sesji czasem opóźnia się nawet o 2 sekundy.
- Muzyka i efekty utrudniają rozpoznawanie mowy, a dobór głosu w trybie dwóch lektorów bywa błędny.
- Nie sprawdziliśmy programu na każdej dystrybucji i karcie graficznej. Testy prowadzimy na Arch Linuksie z procesorem Ryzen 5 3600 i Radeonem RX 6600 XT.
