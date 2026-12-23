# Third-party notices

NarratorVerse is released under the MIT license (`LICENSE`), except VerseTTS. Parts of
the narrator services come from DevVoidPL's GameOpti and keep the same license. VerseTTS
and everything listed below have their own terms.

## In the package

| Part | License |
|---|---|
| Qt 6.11.1 and PySide6 (QtCore, QtGui, QtNetwork, QtMultimedia, QtDBus, QtConcurrent) | LGPL-3.0-only, texts and source links in `Qt-6.11.1` |
| ICU 73.2 | Unicode License |
| ONNX Runtime 1.28.0 | MIT, `ThirdPartyNotices.txt` in the package |
| CTranslate2 4.8.1 | MIT, `CTranslate2-4.8.1-LICENSE.txt` |
| OpenCV 5.0.0 | Apache-2.0, bundled libraries in `OpenCV-5.0.0` |
| NumPy, Pillow, SentencePiece, sacremoses, subword-nmt, regex, OmegaConf, PyYAML, requests | licenses kept with each Python package |
| Shapely 2.2.0 | BSD-3-Clause |
| GEOS 3.14.1, part of Shapely | LGPL-2.1-or-later, source: https://download.osgeo.org/geos/geos-3.14.1.tar.bz2 |
| certifi, tqdm | MPL-2.0 |
| RapidOCR 3.10.0 (library, without models) | Apache-2.0 |
| Tesseract 5.5.2, tessdata_fast (Polish, English), FlatBuffers | Apache-2.0, text in `sentencepiece-LICENSE.txt` |
| Leptonica 1.86.0 | BSD-2-Clause, `Leptonica-1.86.0-LICENSE.txt` |
| OPUS-MT English to Polish 1.9, Jörg Tiedemann and Santhosh Thottingal, packaged by Argos Open Tech | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Stanza English tokenizer in the same translation package, Stanford NLP Group, trained on Universal Dependencies English EWT | Apache-2.0 |
| Svelte, Tauri API | `Interface-dependencies.txt` |
| Tauri and other Rust packages | `Rust-dependencies.txt` |

The `_ext` module of CTranslate2 had about 60 MB of empty padding between its segments
removed. Its code is unchanged. Unused modules were left out of the Python packages.

## VerseTTS

The code in `verse` and the VerseTTS voice and prosody models, also those in the add-on for
creating voices, are Copyright (c) 2026 DevVoidPL and licensed under the PolyForm Strict
License 1.0.0, text in `verse/LICENSE.md`.

### Additional permissions from DevVoidPL

**Creating voices.** You may create voices with the built-in tool, which adjusts the models,
and use those voices and their audio for noncommercial purposes.

**Videos and live streams.** You may use the program and the built-in VerseTTS voice to make
videos and live streams, publish them with the narrator's speech in them, and earn money from
them, for example through ads, subscriptions, donations, sponsorship or sales. You do not have
to pay or give credit. This permission covers only the voice shipped with the program. It does
not cover voices made with the voice creation add-on, and it does not allow you to:

- sell, share or rent VerseTTS, its models or its voices,
- offer speech generated with VerseTTS as a service or build it into another product,
- use the generated speech to train other speech models.

These permissions add to the PolyForm Strict License and do not limit it. They give no rights
to the game, its text, music or other material shown in a recording.

### Files with other terms

| File | Source and license |
|---|---|
| `praat.py` | DevVoidPL, MIT |
| `versetts/model/vocos.onnx` | Vocos by Gemelo AI (`charactr/vocos-mel-24khz`), converted to ONNX, MIT, `Vocos-LICENSE.txt` |
| `versetts/model/lexicon.tsv` | Polish MFA dictionary 2.0 by Michael McAuliffe and Morgan Sonderegger, https://mfa-models.readthedocs.io, converted to a smaller phone set and extended, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `versetts/model/english.tsv` | CMU Pronouncing Dictionary, converted to Polish phones, BSD-2-Clause, `CMUdict-LICENSE.txt` |

The default voice was trained on MC Speech, a Polish single-speaker corpus, CC0.

## Downloaded on request

Nothing below is in the package. Each file is fetched from its source and checked
against a pinned SHA-256.

**Creating voices.** Reverb-TTS by Software Mansion, converted to GGUF by JRufer, is licensed
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). It was initialized from
OmniVoice by k2-fsa (CC BY-NC 4.0) and uses the Higgs Audio v2 tokenizer by Boson AI. The add-on
and the voices made with it are for noncommercial use only. Use only recordings of people who
agreed to it, and say that the speech is synthetic when you publish it.

> Built with Higgs Materials licensed from Boson AI USA, Inc., Copyright Boson AI USA, Inc.,
> All Rights Reserved and Meta Llama 3 licensed under the Meta Llama 3 Community License,
> Copyright Meta Platforms, Inc., All Right Reserved.
>
> Meta Llama 3 is licensed under the Meta Llama 3 Community License, Copyright © Meta
> Platforms, Inc. All Rights Reserved. Boson Higgs Audio 2 is licensed under the Boson
> Community License, Copyright © Boson AI USA, Inc. All Rights Reserved.

Texts: `Higgs-Audio-2-LICENSE.txt` and `Llama-3-LICENSE.txt`. Using the add-on is also subject to
the [Llama 3 Acceptable Use Policy](https://llama.meta.com/llama3/use-policy).

The base model that learns a voice was trained on LibriTTS-R by Yuma Koizumi and others
(https://www.openslr.org/141, CC BY 4.0), CML-TTS by Frederico S. Oliveira and others
(https://www.openslr.org/146, CC BY 4.0) and Common Voice 22 Polish (CC0). `replay.pt` in the
add-on holds short excerpts of these corpora as spectrograms. None of the VerseTTS models shipped
by DevVoidPL were trained on speech generated by Reverb-TTS.

| Other parts of the add-on | License |
|---|---|
| audio.cpp by ShugoAI LLC, runs Reverb-TTS | Apache-2.0 |
| PyTorch | BSD-3-Clause |
| ONNX, ONNX Script, SymPy and their dependencies | Apache-2.0, MIT, BSD-3-Clause |
| Praat with Parselmouth, run as a separate process | GPL-3.0-or-later, https://github.com/YannickJadoul/Parselmouth |
| DeepFilterNet | MIT or Apache-2.0 |
| Kim Vocal 2 | MIT |
| CAM++ speaker encoder from 3D-Speaker by Alibaba | Apache-2.0 |
| WeSpeaker ResNet34 trained on VoxCeleb | CC BY 4.0 |
| pyannote segmentation 3.0 | MIT |

**Piper.** piper-tts 1.7.0 with espeak-ng, GPL-3.0-or-later. It runs as a separate
process. Sources: https://github.com/OHF-Voice/piper1-gpl

**Voidek.** A voice for Piper with its own terms, see `VOIDEK-LICENSE.md`.

**Chatterbox Multilingual V3.** Weights by Resemble AI, chatterbox.cpp and ggml, MIT.
The weights were converted to GGUF and quantized to Q8_0. The changes to chatterbox.cpp are in
`UPSTREAM_PATCH.diff` in the add-on.

**Speech recognition.** Faster Whisper and Whisper Small, MIT. Parakeet TDT 0.6B v3 by
NVIDIA, CC BY 4.0, ONNX export by istupakov. Voice selection models are described in
`ASR-Dual-Voice-NOTICE.md`.

**Text recognition and translation.** RapidOCR models, Apache-2.0. Spanish tessdata, Apache-2.0.
OPUS-MT Spanish to English, CC BY 4.0. QuickMT English to Polish, CC BY 4.0.
