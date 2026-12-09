# Pocket TTS Polish 6L

Polski model i tokenizer przygotował shefowl. NarratorVerse używa wersji
`a8630f2a39055d3e5a91acb7922e31bd0c506cfe` na licencji CC BY 4.0.
W konfiguracji zmieniono ścieżki do plików. Dynamiczna kwantyzacja INT8
warstw attention i FFN odbywa się w pamięci na procesorze przez QNNPACK.
[Karta modelu i oryginalne pliki](https://huggingface.co/shefowl/pocket-tts-polish-6l/tree/a8630f2a39055d3e5a91acb7922e31bd0c506cfe) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## Głos domyślny

Wbudowany profil powstał z pliku `reference.wav` udostępnionego przez
shefowl jako próbka demonstracyjna Polish 6L. Karta modelu wskazuje polską
część zbioru CML-TTS na CC BY 4.0. Autorzy zbioru to Frederico S. Oliveira,
Edresson Casanova, Arnaldo Cândido Júnior, Anderson S. Soares i Arlindo R.
Galvão Filho. Zbiór korzysta z nagrań audiobooków Multilingual LibriSpeech.
[Próbka źródłowa](https://huggingface.co/shefowl/pocket-tts-polish-6l/blob/a8630f2a39055d3e5a91acb7922e31bd0c506cfe/reference.wav) · [CML-TTS na OpenSLR](https://www.openslr.org/146/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Próbka ma 8,56 s, mono PCM16 24 kHz. Jej SHA-256 to
`c00d0cf6841e0e2b437506d167b052b2b94615aeca5afef2124278a8682dbb66`.
Z zakodowanej próbki wyeksportowano stan głosu `default.safetensors`.
Paczka zawiera ten stan i dane o pochodzeniu próbki.

## Środowisko

Pocket TTS 4.0.1 (Kyutai) jest na licencji MIT. Tekst licencji znajduje się
w `pocket/lib/python3.14/site-packages/pocket_tts-4.0.1.dist-info/licenses/LICENSE`.
Paczka zachowuje także informacje licencyjne CPythona, PyTorch i pozostałych
składników środowiska. [Pocket TTS](https://github.com/kyutai-labs/pocket-tts)
