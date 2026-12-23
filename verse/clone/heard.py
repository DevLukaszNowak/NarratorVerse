import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from versetts.clone import RATE, resample
from versetts.numbers import normalize


def plain(text):
    return "".join(re.findall("[a-ząćęłńóśźż]+", normalize(text).lower())).replace("ó", "u").replace("rz", "ż").replace("ch", "h")


def mistakes(text, heard):
    a, b = plain(text), plain(heard)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (x != y))
    return row[-1] / max(1, len(a))


class Listener:
    def __init__(self, command):
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.folder = TemporaryDirectory()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.kill()
        self.process.wait()
        self.folder.cleanup()

    def __call__(self, x, words=False):
        raw = Path(self.folder.name) / "x"
        resample(x, RATE, 16000).astype(np.float32).tofile(raw)
        try:
            self.process.stdin.write(json.dumps({"raw": str(raw), "words": words}).encode() + b"\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
        except BrokenPipeError:
            line = b""
        if not line:
            raise RuntimeError("Rozpoznawanie mowy zakończyło pracę. Napraw komponent Whisper Small w zakładce Modele.")
        return json.loads(line)
