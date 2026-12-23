import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
import numpy as np

CHECK = ("Zaczekaj chwilę. Ktoś otworzył drzwi, zgaś światło i chodź za mną.", "Gdzie schowałeś klucz do północnej wieży?",
         "Kiedy przyjechałem do tego miasta, nie miałem nic poza starą walizką.", "Uciekaj stąd, zanim wrócą!")
MEMORY = 2.2
MOST = 240


def free_memory():
    with open("/proc/meminfo") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("MemAvailable")) / 1e6


def decoded(source, ffmpeg):
    run = subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-t", str(MOST), "-i", source, "-vn", "-ac", "1", "-ar", "24000", "-f", "f32le", "-"], capture_output=True)
    x = np.frombuffer(run.stdout, np.float32).astype(np.float64)
    if run.returncode or len(x) < 24000:
        raise ValueError("Nie udało się odczytać dźwięku z tego pliku. Wybierz nagranie WAV, MP3, FLAC, OGG albo M4A.")
    if np.abs(x).max() < 1e-3:
        raise ValueError("Nagranie jest ciche na całej długości.")
    return x


def sample(s, tell):
    from clone import sample as work
    from clone.heard import Listener
    tell("odczyt")
    raw = decoded(s["source"], s["models"]["ffmpeg"])
    with Listener(s["words"]) as listener:
        return work.prepare(raw, s["folder"], s["models"], listener, tell)


def likeness(engine, model, texts, real, listener):
    from clone.speaker import Encoder
    from versetts.clone import load
    encoder = Encoder(model)
    unit = lambda v: v / np.linalg.norm(v)
    from clone.heard import mistakes
    said = [np.concatenate(list(engine.stream(t))) for t in texts]
    own, new = (unit(np.mean([encoder(x) for x in xs], 0)) for xs in ([load(w) for w in real], said))
    return float(own @ new), float(np.mean([mistakes(t, listener(x)["text"]) for t, x in zip(texts, said)]))


def voice(s, tell):
    from clone import teacher
    from clone.heard import Listener
    folder, out = Path(s["folder"]), Path(s["voice"])
    real, best = ([tuple(x) for x in json.loads((folder / n).read_text())] for n in ("fragmenty/fragmenty.json", "wzorce.json"))
    texts = json.loads(Path(s["texts"]).read_text())
    tell("nauczyciel")
    teacher.read(texts, best, folder / "zdania", lambda i, n: tell("nauczyciel", i, n), lambda: teacher.Reverb(s["reverb"], s["reverb_model"], s["threads"]))
    with Listener(s["words"]) as listener:
        good = teacher.approved(texts, folder / "zdania", listener, lambda i, n: tell("sprawdzanie", i, n))
    if len(good) < 25:
        raise RuntimeError(f"Reverb przeczytał poprawnie tylko {len(good)} z {len(texts)} zdań tym głosem. Wybierz wyraźniejsze nagranie.")
    if free_memory() < MEMORY:
        raise RuntimeError("Za mało wolnej pamięci na naukę głosu. Zamknij grę lub inne programy i spróbuj ponownie. Zdania są zapisane, więc ten etap się nie powtórzy.")
    tell("prozodia")
    from clone.prepare import prepare
    prepare(out, real, good, threads=s["threads"], tell=lambda i, n: tell("barwa", i, n))
    tell("kontrola")
    from versetts.engine import Engine
    with Listener(s["words"]) as listener:
        close, wrong = likeness(Engine(out, threads=2), s["judge"], CHECK, [w for w, _ in real], listener)
    return dict(podobienstwo=round(close, 3), bledy=round(wrong, 3), zdania=len(good), fragmenty=len(real))


def orphaned(parent):
    while os.getppid() == parent:
        time.sleep(1)
    if os.getpgrp() == os.getpid():
        os.killpg(0, signal.SIGKILL)
    os._exit(1)


def main():
    out = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    send = lambda **k: print(json.dumps(k, ensure_ascii=False), file=out, flush=True)
    s = json.loads(Path(sys.argv[1]).read_text())
    os.nice(s.get("nice", 10))
    threading.Thread(target=orphaned, args=(os.getppid(),), daemon=True).start()
    try:
        send(wynik={"probka": sample, "glos": voice}[s["zadanie"]](s, lambda stage, done=0, total=0: send(etap=stage, ile=done, z=total)))
    except (ValueError, RuntimeError, OSError) as error:
        import traceback
        traceback.print_exc()
        send(blad=str(error)[:400] or type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
