import json
import sys

sys.path.insert(0, sys.argv[1])
import numpy as np
from faster_whisper import WhisperModel

model = WhisperModel(sys.argv[2], device="cpu", compute_type="int8", cpu_threads=int(sys.argv[3]), local_files_only=True)
for line in sys.stdin:
    job = json.loads(line)
    x = np.fromfile(job["raw"], np.float32)
    language, sure = "pl", 1.
    if job.get("words"):
        found = dict(model.detect_language(x, language_detection_segments=3)[2])
        language, sure = max(found, key=found.get), found.get("pl", 0.)
    parts = model.transcribe(x, language="pl", beam_size=5, word_timestamps=bool(job.get("words")), condition_on_previous_text=False)[0]
    parts = list(parts)
    out = {"text": " ".join(p.text.strip() for p in parts), "language": language, "polish": sure}
    if job.get("words"):
        out["words"] = [[float(w.start), float(w.end), w.word, float(w.probability)] for p in parts for w in p.words or ()]
    print(json.dumps(out, ensure_ascii=False), flush=True)
