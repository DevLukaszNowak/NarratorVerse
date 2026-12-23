"""VerseTTS: stały lokalny proces, strumień PCM, wymowa zagranicznych nazw. Anulowanie nie wyładowuje modelu."""
import json
import os
from pathlib import Path
import re
import select
import shutil
import struct
import subprocess
import sys
from threading import Lock, RLock
from time import monotonic

from game_optimization_linux.models.narrator import PcmAudio

VERSE_ID = 'verse'
VOICE_ID = 'mc'
CUSTOM_ID = re.compile(r'verse-[0-9a-f]{24}')
RATE = 24000
THREADS = 1
GAIN = 5.5                                                  # głośność zbliżona do Voidka, szczyty łagodnie ograniczone
NICE = 5
START_TIMEOUT_S = 60
REPLY_TIMEOUT_S = 30
DICTIONARY = """# Własna wymowa dla VerseTTS. Jeden wpis w wierszu: nazwa = polski zapis wymowy.
# Wpis obejmuje też odmianę (Michaela, Michaelowi). Zmiany działają od następnej kwestii.
# Usuń znak # z początku wiersza, aby włączyć przykład:
# Yennefer = jenefer
# Nguyen = nłijen
"""


class VerseTtsProvider:
    provider_id = VERSE_ID
    default_voice_id = VOICE_ID
    supports_request_epochs = True

    def __init__(self, root='/app/share/narratorverse/verse', data=None, threads=THREADS, voices=None):
        self.root, self.threads = Path(root), threads
        self.custom_dir = Path(voices) if voices else None
        data = data or Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'narratorverse/narrator/verse'
        self.dictionary = Path(data) / 'wymowa.txt'
        self._state = RLock()
        self._serial = Lock()
        self._epoch = 0
        self._request = 0
        self._process = None
        self._voice = ''
        self.model_prepare_reused = None

    @property
    def available(self):
        folder = self.root / 'versetts'
        return all((folder / name).is_file() for name in (
            'worker.py', 'model/voice.onnx', 'model/prosody.onnx', 'model/vocos.onnx', 'model/lexicon.tsv'))

    @property
    def available_voice_ids(self):
        return tuple(voice['voice_id'] for voice in self.voices() if voice['installed'])

    def _folder(self, voice_id):
        if self.custom_dir is None or not CUSTOM_ID.fullmatch(voice_id):
            return None
        folder = self.custom_dir / voice_id
        return folder if folder.is_dir() else None

    @staticmethod
    def _complete(folder):
        return all((folder / name).is_file() for name in ('voice.onnx', 'prosody.onnx', 'default.npz', 'vocos.onnx', 'lexicon.tsv'))

    def _mend(self, folder):
        for path in folder.iterdir():
            if path.is_symlink() and not path.exists() and (shared := self.root / 'versetts/model' / path.name).is_file():
                path.unlink()
                path.symlink_to(shared)

    def voices(self):
        rows = [{'voice_id': VOICE_ID, 'name': 'Lektor MC', 'language': 'pl', 'installed': self.available}]
        folders = sorted(self.custom_dir.glob('verse-*')) if self.custom_dir and self.custom_dir.is_dir() else []
        for folder in folders:
            if CUSTOM_ID.fullmatch(folder.name):
                try:
                    self._mend(folder)
                except OSError:
                    pass
                try:
                    name = str(json.loads((folder / 'meta.json').read_text())['name'])
                except (OSError, ValueError, KeyError, TypeError):
                    name = 'Głos bez nazwy'
                rows.append({'voice_id': folder.name, 'name': name, 'language': 'pl', 'custom': True,
                             'installed': self.available and self._complete(folder)})
        return rows

    def remove_custom_voice(self, voice_id):
        folder = self._folder(voice_id)
        if folder is None:
            raise ValueError('Nie znaleziono głosu VerseTTS.')
        if self._voice == voice_id:
            self.release()
        shutil.rmtree(folder)
        return True

    @property
    def worker_pid(self):
        with self._state:
            return self._process.pid if self._process is not None and self._process.poll() is None else 0

    def require_component(self, voice_id):
        if not self.available:
            raise RuntimeError('Brak plików VerseTTS w tej paczce. Zaktualizuj aplikację.')
        if voice_id != VOICE_ID:
            folder = self._folder(voice_id)
            if folder is None:
                raise RuntimeError('Wybrany głos VerseTTS został usunięty. Wybierz inny w ustawieniach głosu.')
            if not self._complete(folder):
                raise RuntimeError('Pliki tego głosu VerseTTS są niekompletne. Usuń go i utwórz ponownie.')
        return self.root

    def request_epoch(self):
        with self._state:
            return self._epoch

    def cancel(self):
        """Przerywa bieżącą kwestię po najbliższym bloku. Model zostaje w pamięci."""
        with self._state:
            self._epoch += 1
            process, request = self._process, self._request
            if process is not None and process.poll() is None:
                try:
                    process.stdin.write(json.dumps({'cancel': request}).encode() + b'\n')
                    process.stdin.flush()
                except (OSError, ValueError):
                    pass

    close = cancel

    def release(self):
        """Zwalnia pamięć: inny silnik albo zamknięcie aplikacji."""
        with self._state:
            self._epoch += 1
            process, self._process = self._process, None
        self._kill(process)

    @staticmethod
    def _kill(process):
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()

    def _check(self, epoch, cancelled=None):
        with self._state:
            if self._epoch != epoch or (cancelled is not None and cancelled()):
                raise RuntimeError('VerseTTS: anulowano.')

    def _write_dictionary(self):
        try:
            if not self.dictionary.exists():
                self.dictionary.parent.mkdir(parents=True, exist_ok=True)
                self.dictionary.write_text(DICTIONARY, encoding='utf-8')
        except OSError:
            pass                                            # brak słownika nie blokuje mowy

    def _packet(self, process, timeout, epoch, cancelled=None):
        """Cały pakiet albo wyjątek. Anulowanie jest sprawdzane tylko na granicy pakietów, żeby nie zgubić synchronizacji."""
        deadline = monotonic() + timeout
        while not select.select([process.stdout], [], [], .05)[0]:
            self._check(epoch, cancelled)
            if monotonic() > deadline:
                raise TimeoutError('VerseTTS przekroczył czas odpowiedzi.')
        kind, key, size = struct.unpack('!cII', self._exact(process, 9, deadline))
        if size > 16 * 1024 * 1024:
            raise ValueError('Nieprawidłowy pakiet VerseTTS.')
        return kind, key, self._exact(process, size, deadline)

    @staticmethod
    def _exact(process, size, deadline):
        packet = bytearray()
        while len(packet) < size:
            if monotonic() > deadline:
                raise TimeoutError('VerseTTS przekroczył czas odpowiedzi.')
            if select.select([process.stdout], [], [], .05)[0]:
                data = os.read(process.stdout.fileno(), size - len(packet))
                if not data:
                    raise EOFError('Proces VerseTTS zakończył pracę.')
                packet += data
        return bytes(packet)

    def _start(self, epoch, voice_id):
        with self._state:
            self._check(epoch)
            process = self._process
            if process is not None:
                if process.poll() is None and self._voice == voice_id:
                    return process, None
                self._discard(process)
            self._voice = voice_id
            self._write_dictionary()
            settings = {'threads': self.threads, 'user': str(self.dictionary), 'gain': GAIN, 'nice': NICE}
            if voice_id != VOICE_ID:
                settings['model'] = str(self._folder(voice_id))
            code = 'import sys; sys.path[:0] = [sys.argv.pop(1)]; from versetts.worker import main; sys.exit(main())'
            started = monotonic()
            self._process = process = subprocess.Popen(
                [sys.executable, '-B', '-c', code, str(self.root), json.dumps(settings)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd='/')
        try:
            kind, _, data = self._packet(process, START_TIMEOUT_S, epoch)
        except (EOFError, TimeoutError, ValueError) as error:
            self._discard(process)
            raise RuntimeError(f'VerseTTS nie uruchomił się: {error}') from error
        except RuntimeError:                                # anulowano w trakcie ładowania
            self._discard(process)
            raise
        if kind != b'R':
            self._discard(process)
            raise RuntimeError('VerseTTS nie uruchomił się: ' + data.decode('utf-8', 'replace'))
        return process, (monotonic() - started) * 1000

    def _discard(self, process):
        with self._state:
            if self._process is process:
                self._process = None
        self._kill(process)

    def prepare(self, voice_id, *, expected_epoch=None):
        epoch = self.request_epoch() if expected_epoch is None else expected_epoch
        self.require_component(voice_id)
        with self._serial:
            self.model_prepare_reused = self._start(epoch, voice_id)[1] is None

    def synthesize_stream(self, text, *, language='pl', voice_id=VOICE_ID, speech_rate=1.0, chunk_callback,
                          cancelled=None, expected_epoch=None, noise_scale=None, noise_w_scale=None):
        if language.lower() not in ('pl', 'pl-pl'):
            raise ValueError('VerseTTS czyta po polsku.')
        if not .5 <= speech_rate <= 2:
            raise ValueError('Tempo musi mieścić się między 0,5 a 2.')
        text = ' '.join(text.split())
        if not any(character.isalnum() for character in text):
            raise ValueError('VerseTTS: brak tekstu do odczytania.')
        self.require_component(voice_id)
        epoch = self.request_epoch() if expected_epoch is None else expected_epoch
        started, pcm = monotonic(), bytearray()
        with self._serial:
            process, startup_ms = self._start(epoch, voice_id)
            with self._state:
                self._check(epoch, cancelled)
                self._request += 1
                request = self._request
                try:
                    process.stdin.write(json.dumps({'id': request, 'text': text, 'tempo': speech_rate}).encode() + b'\n')
                    process.stdin.flush()
                except (OSError, ValueError) as error:
                    self._discard(process)
                    raise RuntimeError('Proces VerseTTS zakończył pracę.') from error
            sent = monotonic()
            try:
                while True:
                    kind, key, data = self._packet(process, REPLY_TIMEOUT_S, epoch, cancelled)
                    if key != request:                      # resztki przerwanej kwestii
                        continue
                    self._check(epoch, cancelled)
                    if kind == b'D':
                        break
                    if kind == b'E':
                        raise ValueError('VerseTTS: ' + data.decode('utf-8', 'replace'))
                    pcm += data
                    chunk_callback(data, RATE)
            except (EOFError, TimeoutError) as error:
                self._discard(process)
                raise RuntimeError(str(error)) from error
            except BaseException:
                with self._state:                           # strażnik zewnętrzny mógł przerwać bez cancel()
                    try:
                        process.stdin.write(json.dumps({'cancel': request}).encode() + b'\n')
                        process.stdin.flush()
                    except (OSError, ValueError):
                        pass
                raise
        if not pcm:
            raise RuntimeError('VerseTTS zwrócił pusty dźwięk.')
        finished = monotonic()
        return PcmAudio(bytes(pcm), RATE, 1, provider_id=self.provider_id, elapsed_ms=(finished - started) * 1000,
                        worker_roundtrip_ms=(finished - sent) * 1000, inference_ms=(finished - sent) * 1000,
                        worker_startup_ms=startup_ms, worker_reused=startup_ms is None,
                        audio_duration_ms=len(pcm) / 48, native_speech_rate=speech_rate)

    def synthesize(self, text, **options):
        return self.synthesize_stream(text, chunk_callback=lambda *_: None, **options)
