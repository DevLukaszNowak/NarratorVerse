# Podgląd i publikacja strony

Z katalogu projektu uruchom:

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory site
```

Otwórz [podgląd lokalny](http://127.0.0.1:8765/). Strona nie potrzebuje kompilacji.

## Wdrożenie

W GitHub Pages jako źródło ustaw GitHub Actions. Uruchom ręcznie przepływ „Publikacja strony NarratorVerse” dla `main`. Publikowany jest katalog `site/`. [Instrukcja GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

Po wdrożeniu sprawdź galerię, instrukcję, porównania i link instalacyjny. Po opublikowaniu Flatpaka 0.4.0 podmień wskazanie publicznego wydania w README i w sekcji pobierania.

## Zrzuty

Kadry Start, OCR, ASR i Głosy pochodzą z natywnego okna zainstalowanej paczki 0.4.0. Przechwycono profil Domyślny bez włączonej sesji OCR lub ASR. Miniatury filmów pochodzą z nagrań opublikowanych przez autora. [Trailer 0.4.0](https://www.youtube.com/watch?v=_p3SCUXbM0o) · [Demonstracja 0.3.0 w GTA V](https://www.youtube.com/watch?v=fh4tBA_t4Jk)
