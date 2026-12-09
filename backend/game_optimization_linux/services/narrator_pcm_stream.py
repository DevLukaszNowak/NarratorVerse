"""One producer feeds PCM while the Qt audio thread drains it in order."""

from threading import Lock


class PcmStream:
    def __init__(self):
        self._lock = Lock()
        self._data = bytearray()
        self.total_bytes = 0
        self.finished = False
        self.aborted = False

    def append(self, chunk):
        if not chunk or len(chunk) % 2:
            raise ValueError("Invalid mono s16le PCM chunk")
        with self._lock:
            if self.finished:
                raise RuntimeError("PCM stream already finished")
            self._data.extend(chunk)
            self.total_bytes += len(chunk)

    def transfer(self, output, capacity):
        with self._lock:
            size = min(capacity, len(self._data))
            if size < 2:
                return 0
            written = output.write(bytes(self._data[:size - size % 2]))
            if written > 0:
                del self._data[:written]
            return written

    def finish(self, *, aborted=False):
        with self._lock:
            self.finished = True
            self.aborted = aborted
            if aborted:
                self._data.clear()
