# Dobór głosu w ASR

Komponent opcjonalny `asr.dual-voice` zawiera dwa pliki ONNX. Manifest `backend/narratorverse/asr_assets.json` przypina rewizje, rozmiary i sumy SHA-256. Aplikacja analizuje dźwięk lokalnie.

- `gender.onnx` pochodzi z modelu Syntropic Signal (Kamil Biduś), Gender Voice Classifier, na licencji MIT według karty producenta. [Karta i pliki modelu](https://huggingface.co/syntropicsignal-ai/gender-voice-classifier/tree/412d58a2c62d4d2c54f63fe8519110d1c7b09a6c)
- `overlap.onnx` to eksport ONNX Community modelu pyannote Segmentation 3.0, wariant UINT8, na licencji MIT. [Oryginalny model](https://huggingface.co/pyannote/segmentation-3.0) · [Eksport ONNX](https://huggingface.co/onnx-community/pyannote-segmentation-3.0/tree/733a93b6473d019a773298e08cefa686894b1854)
- Powerset multi-class cross entropy loss for neural speaker diarization, Alexis Plaquet i Hervé Bredin, Interspeech 2023. [Publikacja](https://www.isca-archive.org/interspeech_2023/plaquet23_interspeech.html)
