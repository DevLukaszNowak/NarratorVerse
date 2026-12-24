# VerseTTS i VerseOCR

VerseTTS to silnik mowy NarratorVerse i narzędzie, które uczy go głosu z krótkiego nagrania. VerseOCR odczytuje napisy z ekranu.

- `versetts` zamienia tekst na dźwięk. Wymaga tylko numpy i ONNX Runtime.
- `clone` przygotowuje nagranie i uczy nowy głos. Potrzebuje dodatku z zakładki **Modele**.
- `ocr` to miejsce na modele VerseOCR. Kod, który je uruchamia, jest w `backend/narratorverse/verse_ocr`.

Wag modeli (`*.onnx`) nie ma w repozytorium. Są w paczce Flatpak.

## Licencja

Copyright (c) 2026 DevVoidPL

Kod i modele VerseTTS oraz modele VerseOCR są na licencji [PolyForm Strict 1.0.0](LICENSE.md).

**Wolno za darmo:**

- używać silników prywatnie i w innych celach niekomercyjnych,
- nagrywać filmy i prowadzić transmisje z wbudowanym głosem VerseTTS, a także na nich zarabiać (reklamy, subskrypcje, wpłaty, sponsorzy),
- tworzyć w programie własne głosy i używać ich niekomercyjnie.

**Bez mojej zgody nie wolno:**

- sprzedawać silników, modeli ani głosów, udostępniać ich dalej ani oferować jako usługi,
- przerabiać kodu lub wkładać go do innego programu,
- zarabiać na głosach utworzonych z nagrania. Dodatek, który je tworzy, zawiera model na licencji CC BY-NC 4.0.

To skrót. Obowiązuje tekst licencji i dodatkowe zgody z pliku [NOTICE](../licenses/NOTICE.md). Są tam też osobne warunki słowników, wokodera Vocos i `praat.py`.
