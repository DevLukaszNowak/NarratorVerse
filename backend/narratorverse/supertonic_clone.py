"""One-shot local preparation of a Supertonic 3 JSON voice style."""
import fcntl
import json
import os
import selectors
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import monotonic
from uuid import uuid4

from .supertonic_tts import MAX_STYLE_BYTES


VOICE_BASES = ('auto', 'male', 'female')
STAGES = ('select-preset', 'mix-presets', 'mix-rows', 'refine',
          'selecting', 'calibrating', 'fitting', 'tempo')
MAX_WAV_BYTES = 32 * 1024 * 1024
MAX_JOB_SECONDS = 30 * 60
WORKER_EXIT_SECONDS = 30
STYLE_FIELDS = {'style_ttl', 'style_dp'}


@dataclass
class VoiceCloneJob:
    id: str = field(default_factory=lambda: uuid4().hex)
    cancelled: Event = field(default_factory=Event)
    progress: tuple = ('choosing', 0, 0)
    state: str = 'running'
    error: str = ''
    voice_id: str | None = None
    name: str = ''
    _lock: Lock = field(default_factory=Lock, repr=False)

    def request_cancel(self):
        with self._lock:
            if self.state != 'running' or self.progress[0] == 'saving':
                return False
            self.cancelled.set()
            return True

    def begin_save(self):
        with self._lock:
            if self.cancelled.is_set():
                return False
            self.report('saving')
            return True

    def report(self, stage, done=0, total=0):
        self.progress = stage, done, total

    def view(self):
        stage, done, total = self.progress
        state = 'cancelling' if self.state == 'running' and self.cancelled.is_set() else self.state
        return {'id': self.id, 'state': state, 'stage': stage, 'done': done, 'total': total,
                'error': self.error, 'voice_id': self.voice_id}


def validate_reference(audio):
    try:
        with wave.open(audio, 'rb') as wav:
            channels, width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
            if channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8000 <= rate <= 192000:
                raise ValueError('Wybierz próbkę WAV PCM w mono lub stereo.')
            frames = wav.getnframes()
            if not 3 <= frames / rate <= 20:
                raise ValueError('Próbka WAV musi mieć od 3 do 20 sekund.')
            wav.setpos(frames - 1)
            if len(wav.readframes(1)) != channels * width:
                raise ValueError('Plik WAV jest niekompletny.')
    except (wave.Error, EOFError) as error:
        raise ValueError('Wybierz lokalny plik WAV PCM.') from error


def read_style(process, cancelled, report):
    deadline = monotonic() + MAX_JOB_SECONDS
    partial = bytearray()
    result = None
    failure = None
    invalid = 'Konwerter Supertonic 3 zwrócił nieprawidłowe dane.'
    with selectors.DefaultSelector() as streams:
        streams.register(process.stdout, selectors.EVENT_READ)
        while not cancelled.is_set():
            if monotonic() >= deadline:
                raise RuntimeError('Przygotowanie głosu Supertonic 3 przekroczyło limit czasu.')
            if not streams.select(.1):
                continue
            data = os.read(process.stdout.fileno(), 64 * 1024)
            if not data:
                break
            partial.extend(data)
            while (offset := partial.find(b'\n')) >= 0:
                if offset > MAX_STYLE_BYTES or result is not None or failure is not None:
                    raise RuntimeError(invalid)
                try:
                    frame = json.loads(partial[:offset])
                except (ValueError, RecursionError) as error:
                    raise RuntimeError(invalid) from error
                del partial[:offset + 1]
                if not isinstance(frame, dict):
                    raise RuntimeError(invalid)
                if frame.keys() == {'error'}:
                    failure = frame['error']
                    if not isinstance(failure, str) or not 1 <= len(failure) <= 300:
                        raise RuntimeError(invalid)
                elif 'style' in frame:
                    result = frame['style']
                    if not isinstance(result, dict) or result.keys() != STYLE_FIELDS:
                        raise RuntimeError(invalid)
                else:
                    stage, done, total = (frame.get(key) for key in ('stage', 'done', 'total'))
                    if stage not in STAGES or type(done) is not int or type(total) is not int or not 0 < done <= total:
                        raise RuntimeError(invalid)
                    report(stage, done, total)
            if len(partial) > MAX_STYLE_BYTES:
                raise RuntimeError(invalid)
    if cancelled.is_set():
        return None
    exit_deadline = min(deadline, monotonic() + WORKER_EXIT_SECONDS)
    while (exit_code := process.poll()) is None:
        remaining = exit_deadline - monotonic()
        if remaining <= 0:
            raise RuntimeError('Proces dopasowania Supertonic 3 nie zakończył pracy w wyznaczonym czasie.')
        if cancelled.wait(min(.1, remaining)):
            return None
    if exit_code:
        raise RuntimeError(failure or 'Dopasowanie Supertonic 3 zakończyło się błędem. Sprawdź nagranie i komponenty.')
    if partial or result is None or failure is not None:
        raise RuntimeError(invalid)
    return result


class SupertonicClone:
    def __init__(self, component, provider):
        self.component = Path(component)
        self.provider = provider
        self.worker = Path(__file__).with_name('supertonic_match_worker.py')

    @property
    def available(self):
        from .supertonic_match_assets import match_runtime_present

        return (self.worker.is_file() and self.provider.runtime is not None
                and self.provider.runtime_available() and self.provider.model_present()
                and match_runtime_present(self.component))

    def prepare_style(self, source, name, transcript, job, base='auto'):
        from .supertonic_match_assets import verify_match_runtime

        if base not in VOICE_BASES:
            raise ValueError('Wybierz prawidłowy głos bazowy.')
        job.report('preparing')
        if not self.available:
            raise RuntimeError('Zainstaluj model Supertonic 3 i komponent Dopasowanie barwy głosu.')
        self.provider._verify_model()
        if job.cancelled.is_set():
            return None
        if not verify_match_runtime(self.component):
            raise RuntimeError('Pliki komponentu dopasowania barwy są niekompletne. Napraw komponent.')
        if not source.is_file():
            raise ValueError('Wybierz lokalny plik WAV PCM.')
        fd = os.memfd_create('supertonic-reference', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        with os.fdopen(fd, 'w+b') as audio, TemporaryDirectory() as presets:
            size = 0
            with source.open('rb') as original:
                while block := original.read(64 * 1024):
                    if job.cancelled.is_set():
                        return None
                    size += len(block)
                    if size > MAX_WAV_BYTES:
                        raise ValueError('Próbka WAV może mieć najwyżej 32 MB.')
                    audio.write(block)
            audio.seek(0)
            seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
            fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
            validate_reference(audio)
            for directory, prefix in ((self.provider.model / 'voice_styles', 'M'), (self.component / 'presets', 'F')):
                for index in range(1, 6):
                    voice = f'{prefix}{index}.json'
                    (Path(presets) / voice).symlink_to((directory / voice).resolve())
            if job.cancelled.is_set():
                return None
            request = {'wav': f'/proc/self/fd/{fd}', 'transcript': transcript, 'base': base,
                       'onnx': str(self.provider.model / 'onnx'), 'presets': presets}
            env = dict(os.environ, OMP_NUM_THREADS='2', MKL_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1',
                       HF_HUB_OFFLINE='1', CUDA_VISIBLE_DEVICES='',
                       NARRATORVERSE_MATCH_PARENT=str(os.getpid()))
            command = [sys.executable, '-I', '-S', '-B', str(self.worker),
                       str(self.component.resolve()), str(self.provider.runtime.resolve())]
            with subprocess.Popen(command, env=env, pass_fds=(fd,), stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE) as process:
                try:
                    process.stdin.write(json.dumps(request).encode('utf-8'))
                    process.stdin.close()
                    style = read_style(process, job.cancelled, job.report)
                finally:
                    self.provider._terminate(process)
        if style is None or not job.begin_save():
            return None
        data = json.dumps(style, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
        return self.provider.install_style(data, name, job.cancelled, replace_name=True)
