# Redystrybucja pakietu

Spis składników i licencji: [NOTICE](../licenses/NOTICE.md).

## Co wynika z budowy paczki

- VerseTTS i modele VerseOCR są na [PolyForm Strict 1.0.0](../verse/LICENSE.md). Paczki z nimi nie wolno udostępniać dalej bez zgody autora. Reszta kodu NarratorVerse jest na MIT.
- Paczka nie zawiera Pipera ani Praata, więc nie ma w niej kodu na GPL. Oba pobiera użytkownik z PyPI, a program uruchamia je w osobnych procesach.
- Qt i PySide6 są na LGPL. W paczce są tylko używane moduły, jako osobne biblioteki współdzielone, które można podmienić. Adresy źródeł leżą w `licenses/Qt-6.11.1/SOURCES.tsv`.
- GEOS przychodzi z Shapely i jest na LGPL-2.1. certifi i tqdm są na MPL-2.0. Ich pliki nie były zmieniane.
- Reverb jest na CC BY-NC 4.0. Program pobiera go z Hugging Face dopiero na prośbę użytkownika i podaje licencję przed pobraniem.
- Voidek ma [własną licencję](../licenses/VOIDEK-LICENSE.md). Głosy importowane przez użytkownika podlegają swoim warunkom.

## Przed publikacją

Udostępnij źródła Qt 6.11.1 i GEOS w tym samym miejscu, co paczkę, albo podaj działające adresy dokładnie tych wersji. Sprawdź, czy pliki dodatków w wydaniu mają te same sumy, co `backend/narratorverse/addons.json`.
