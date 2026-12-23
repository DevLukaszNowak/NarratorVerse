import http.client
import json
import socket
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import numpy as np
from clone.heard import mistakes, plain
from clone.sound import write
from versetts.clone import RATE, load

STEPS, SEED = 8, 101


class Local(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost")
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.path)


class Reverb:
    def __init__(self, program, model, threads=4, backend="cpu"):
        self.folder = TemporaryDirectory(prefix="nv-", dir="/tmp")
        self.socket = f"{self.folder.name}/s"
        self.log = Path(self.folder.name) / "log"
        with self.log.open("wb") as log:
            self.process = subprocess.Popen([str(program), "--no-ui", "--host", f"unix:{self.socket}", "--backend", backend, "--threads", str(threads),
                                             "--family", "reverb", "--task", "clon", "--model-id", "reverb", "--model", str(model)],
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=log)

    def __enter__(self):
        for _ in range(1800):
            if Path(self.socket).exists():
                return self
            if self.process.poll() is not None:
                break
            sleep(.05)
        self.__exit__()
        raise RuntimeError("Reverb nie uruchomił się.")

    def __exit__(self, *_):
        self.process.kill()
        self.process.wait()
        self.folder.cleanup()

    def __call__(self, text, wav, words):
        link = Local(self.socket)
        try:
            link.request("POST", "/v1/audio/speech", json.dumps(dict(model="reverb", input=text, voice_ref=str(wav), reference_text=words, language="pl", seed=SEED,
                                                                     response_format="wav", options=dict(num_inference_steps=STEPS))).encode(), {"Content-Type": "application/json"})
            reply = link.getresponse()
            data = reply.read()
        finally:
            link.close()
        if reply.status != 200 or data[:4] != b"RIFF":
            raise RuntimeError(f"Reverb zwrócił błąd {reply.status}.")
        return data


def read(texts, models, out, tell, reverb):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    order = [(i, models[k]) for k in range(len(models)) for i in range(k, len(texts), len(models))]
    with reverb() as run:
        for n, (i, model) in enumerate(order):
            tell(n, len(order))
            if not (out / f"{i:03}.wav").exists():
                part = out / f"{i:03}.tmp"
                part.write_bytes(run(texts[i], *model))
                part.rename(out / f"{i:03}.wav")


def approved(texts, folder, listener, tell, count=60):
    good, folder = [], Path(folder)
    for i, text in enumerate(texts):
        tell(i, len(texts))
        path = folder / f"{i:03}.wav"
        x = load(path)
        loud = np.flatnonzero(np.abs(x) > .03 * np.abs(x).max())
        if not len(loud):
            continue
        seconds, said = (loud[-1] - loud[0]) / RATE, listener(x)["text"]
        if mistakes(text, said) > .08 or len(plain(said)) < .92 * len(plain(text)) or not .038 < seconds / len(text) < .15 or seconds > 14:
            continue
        write(folder / f"dobre-{i:03}.wav", x[max(0, loud[0] - 3600):loud[-1] + 3600])
        good.append((str(folder / f"dobre-{i:03}.wav"), text))
        if len(good) == count:
            break
    return good
