"""Resident CPU/Vulkan Chatterbox Multilingual V3 provider."""
import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
import wave
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from game_optimization_linux.models.narrator import PcmAudio
from .audio_tempo import stretch_pcm
from .chatterbox_components import MODEL_COMPONENT, VULKAN_COMPONENT, chatterbox_component_statuses


CHATTERBOX_ID = "chatterbox-mtl-v3-vulkan"
CUSTOM_ID = re.compile(r"chatterbox-[0-9a-f]{24}")
REFERENCE_VERSION = b'chatterbox-mtl-v3-reference-v3\0'
MAX_REFERENCE_BYTES = 100 * 1024 * 1024
REFERENCE_FILES = ("embedding.npy", "prompt_token.npy", "prompt_feat.npy",
                   "speaker_emb.npy", "cond_prompt_speech_tokens.npy")
RATE = 24000
PCM_TIMEOUT_S = 5.0
CHATTERBOX_PERFORMANCE_MODES = ('quality', 'economy', 'economy-fast')
CHATTERBOX_DEVICE_MODES = ('gpu', 'gpu-paced', 'hybrid', 'cpu')
_PERFORMANCE_SETTINGS = {
    'quality': ('10', '25', '10'),
    'economy': ('1024', '1024', '10'),
    'economy-fast': ('1024', '1024', '7'),
}
logger = logging.getLogger(__name__)


def performance_diagnostics_enabled():
    return os.environ.get('NARRATORVERSE_CHATTERBOX_DIAGNOSTICS') == '1'


def performance_event(kind, **fields):
    logger.info('NV_PERF %s', json.dumps({'kind': kind, 'ts_ns': time.time_ns(),
                                        'monotonic_ns': time.monotonic_ns(), **fields}, separators=(',', ':')))


class ChatterboxComponentMissing(RuntimeError):
    pass


def validate_voice_name(name):
    name = name.strip() if isinstance(name, str) else ''
    if not 1 <= len(name) <= 100 or not name.isprintable():
        raise ValueError('Podaj nazwę głosu od 1 do 100 znaków.')
    return name


def _validate_reference(source):
    try:
        with wave.open(str(source), 'rb') as wav:
            if (wav.getnchannels() not in (1, 2) or wav.getsampwidth() not in (1, 2, 3, 4)
                    or not 8000 <= wav.getframerate() <= 192000):
                raise ValueError('Wybierz próbkę WAV PCM w mono lub stereo.')
            duration = wav.getnframes() / wav.getframerate()
            if not 5 < duration <= 60:
                raise ValueError('Próbka WAV musi mieć ponad 5 s i najwyżej 60 s.')
            wav.setpos(wav.getnframes() - 1)
            if len(wav.readframes(1)) != wav.getnchannels() * wav.getsampwidth():
                raise ValueError('Plik WAV jest niekompletny.')
    except (wave.Error, EOFError) as error:
        raise ValueError('Wybierz lokalną próbkę w formacie WAV PCM.') from error


def _prepare_conditioning(path):
    import numpy as np

    tensors = {}
    try:
        for name in REFERENCE_FILES:
            tensor = path / name
            if not 128 < tensor.stat().st_size <= 1024 * 1024:
                raise ValueError(name)
            values = np.load(tensor, allow_pickle=False)
            if name == 'embedding.npy':
                valid = values.shape == (192,) and values.dtype == np.float32
            elif name == 'speaker_emb.npy':
                valid = values.shape == (256,) and values.dtype == np.float32
            elif name == 'prompt_feat.npy':
                valid = values.ndim == 2 and values.shape[1] == 80 and values.dtype == np.float32
            else:
                valid = values.ndim == 1 and values.dtype == np.int32 and (values >= 0).all()
            if not valid or not values.size or not np.isfinite(values).all():
                raise ValueError(name)
            tensors[name] = values
        prompt = tensors['prompt_token.npy']
        token_limit = len(tensors['prompt_feat.npy']) // 2
        if not token_limit:
            raise ValueError('prompt_feat.npy')
        if len(prompt) > token_limit:
            np.save(path / 'prompt_token.npy', prompt[:token_limit], allow_pickle=False)
    except (OSError, ValueError, EOFError) as error:
        raise RuntimeError('Chatterbox nie przygotował kompletu parametrów głosu z próbki.') from error


class ChatterboxTtsProvider:
    provider_id = CHATTERBOX_ID
    supports_request_epochs = True
    default_voice_id = "builtin"
    narration_queue_limit = 1
    narration_max_age_s = 8.0
    audio_queue_limit = 1

    def __init__(self, root, popen=subprocess.Popen, *, custom_dir=None):
        self.root = Path(root)
        self.binary = self.root / "bin/tts-cli"
        self.model = self.root / "models/t3-v3-q8_0.gguf"
        self.s3gen = self.root / "models/s3gen-mtl-q8_0.gguf"
        self.reference = self.root / "reference/02-conditioning"
        self.custom_dir = Path(custom_dir) if custom_dir is not None else None
        self._popen = popen
        self._performance_mode = 'quality'
        self._device_mode = 'gpu'
        self._lock = threading.RLock()
        self._pcm_changed = threading.Condition(self._lock)
        self._start_lock = threading.Lock()
        self._synthesis_lock = threading.Lock()
        self._process = None
        self._process_voice = None
        self.model_prepare_reused = None
        self._epoch = 0
        self._ready_event = threading.Event()
        self._request_event = threading.Event()
        self._pcm = bytearray()
        self._tail = []
        self._error = None
        self._ready = False
        self._pcm_last_update = None
        self._expected_pcm_bytes = None
        self._pcm_count_valid = True
        self._request_done = False
        self._stdout_closed = False
        self._components = ()
        self._verified_files = {}

    def component_statuses(self):
        self._components = chatterbox_component_statuses(self.root, self._environment(), self._verified_files)
        return self._components

    @property
    def component_issue(self):
        if not self._components:
            return MODEL_COMPONENT, 'Trwa sprawdzanie modelu i środowiska Chatterbox.'
        for component in self._components:
            if component.get('component_id') == VULKAN_COMPONENT and self._device_mode in ('cpu', 'hybrid'):
                if component.get('cpu_message'):
                    return VULKAN_COMPONENT, component['cpu_message']
                if self._device_mode == 'cpu' and component.get('cpu_ready'):
                    continue
            if not component['installed']:
                return component['component_id'], component['message']
        return MODEL_COMPONENT, ''

    @property
    def available_voice_ids(self):
        return tuple(row['voice_id'] for row in self.voice_choices if row['installed'])

    @property
    def voice_choices(self):
        ready = self.available
        choices = [{'voice_id': 'builtin', 'name': 'Głos wbudowany', 'custom': False, 'installed': ready},
                   {'voice_id': '02', 'name': '02', 'custom': False, 'installed': ready and self._reference_available}]
        if self.custom_dir is not None:
            for entry in sorted(self.custom_dir.glob('chatterbox-*')):
                if not CUSTOM_ID.fullmatch(entry.name) or not self._has_tensors(entry):
                    continue
                try:
                    name = (entry / 'name').read_text(encoding='utf-8')
                except (OSError, UnicodeError):
                    continue
                choices.append({'voice_id': entry.name, 'name': name, 'custom': True, 'installed': ready})
        return choices

    @property
    def available(self):
        return not self.component_issue[1]

    @property
    def _reference_available(self):
        return self._has_tensors(self.reference)

    @staticmethod
    def _has_tensors(path):
        return all((path / name).is_file() for name in REFERENCE_FILES)

    def require_component(self, voice_id):
        if voice_id not in ("02", "builtin") and not CUSTOM_ID.fullmatch(voice_id):
            raise ValueError("Nieznany głos Chatterbox")
        _, issue = self.component_issue
        if issue:
            raise ChatterboxComponentMissing(issue)
        if voice_id == "builtin":
            return None
        if voice_id == "02":
            if not self._reference_available:
                raise RuntimeError("Brakuje próbki głosu 02.")
            return self.reference
        if self.custom_dir is not None and self._has_tensors(self.custom_dir / voice_id):
            return self.custom_dir / voice_id
        raise RuntimeError('Wybrany głos Chatterbox został usunięty. Wybierz dostępny głos.')

    def _environment(self):
        env = dict(os.environ)
        env.pop('GGML_VK_VISIBLE_DEVICES', None)
        env['LD_LIBRARY_PATH'] = os.pathsep.join(filter(None, (str(self.root / 'lib'), env.get('LD_LIBRARY_PATH'))))
        return env

    def import_reference(self, source, cancelled=None, *, name=None):
        self.require_component('builtin')
        if self.custom_dir is None:
            raise RuntimeError('Brak katalogu na własne głosy Chatterbox.')
        cancelled = cancelled if cancelled is not None else threading.Event()
        source = Path(source)
        name = validate_voice_name(name if name is not None else source.stem)
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.custom_dir) as temporary:
            staging = Path(temporary)
            reference = staging / 'reference.wav'
            digest = hashlib.sha256(REFERENCE_VERSION)
            size = 0
            with source.open('rb') as original, reference.open('wb') as copy:
                while block := original.read(64 * 1024):
                    if cancelled.is_set():
                        return None
                    size += len(block)
                    if size > MAX_REFERENCE_BYTES:
                        raise ValueError('Próbka WAV może mieć najwyżej 100 MB.')
                    digest.update(block)
                    copy.write(block)
            _validate_reference(reference)
            voice_id = 'chatterbox-' + digest.hexdigest()[:24]
            destination = self.custom_dir / voice_id
            conditioning = staging / voice_id
            with self._synthesis_lock, TemporaryFile() as log:
                if cancelled.is_set():
                    return None
                if self._has_tensors(destination):
                    staged_name = staging / 'name'
                    staged_name.write_text(name, encoding='utf-8')
                    staged_name.replace(destination / 'name')
                    return voice_id
                process = self._popen([str(self.binary), '--model', str(self.model), '--s3gen-gguf', str(self.s3gen),
                                       '--reference-audio', str(reference), '--save-voice', str(conditioning),
                                       '--language', 'pl', '--threads', '2', '--n-gpu-layers', '0'],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                                      env=self._environment())
                deadline = time.monotonic() + 600
                try:
                    while process.poll() is None:
                        if cancelled.wait(.1):
                            return None
                        if time.monotonic() >= deadline:
                            raise RuntimeError('Przygotowanie głosu Chatterbox przekroczyło 10 minut.')
                    if process.returncode:
                        log.seek(max(0, log.seek(0, os.SEEK_END) - 2048))
                        logger.error('Chatterbox voice import failed: %s', log.read().decode('utf-8', 'replace'))
                        raise RuntimeError('Chatterbox nie mógł przygotować głosu z tego pliku WAV.')
                    _prepare_conditioning(conditioning)
                finally:
                    self._terminate(process)
                if cancelled.is_set():
                    return None
                (conditioning / 'name').write_text(name, encoding='utf-8')
                if destination.exists():
                    destination.rename(staging / 'incomplete-profile')
                conditioning.rename(destination)
            return voice_id

    def remove_custom_voice(self, voice_id):
        if self.custom_dir is None or not CUSTOM_ID.fullmatch(voice_id):
            raise ValueError('Można usunąć tylko zaimportowany głos Chatterbox.')
        with self._synthesis_lock, TemporaryDirectory(dir=self.custom_dir) as temporary:
            (self.custom_dir / voice_id).rename(Path(temporary) / voice_id)
            if self._process_voice == voice_id:
                self.cancel()

    @property
    def performance_mode(self):
        with self._lock:
            return self._performance_mode

    def set_performance_mode(self, mode):
        if mode not in CHATTERBOX_PERFORMANCE_MODES:
            raise ValueError('Nieznany tryb wydajności Chatterbox.')
        with self._lock:
            if mode == self._performance_mode:
                return
            self._performance_mode = mode
            process = self._invalidate()
        self._terminate(process)

    @property
    def device_mode(self):
        with self._lock:
            return self._device_mode

    def set_device_mode(self, mode):
        if mode not in CHATTERBOX_DEVICE_MODES:
            raise ValueError('Nieznane urządzenie Chatterboxa.')
        with self._lock:
            if mode == self._device_mode:
                return
            self._device_mode = mode
            process = self._invalidate()
        self._terminate(process)

    def request_epoch(self):
        with self._lock:
            return self._epoch

    def _invalidate(self):
        with self._lock:
            self._epoch += 1
            process, self._process = self._process, None
            self._ready_event.set()
            self._request_event.set()
            self._pcm_changed.notify_all()
        return process

    def cancel(self):
        self._terminate(self._invalidate())

    close = cancel

    def _discard(self, process):
        with self._lock:
            if self._process is process:
                self._process = None
        self._terminate(process)

    @staticmethod
    def _terminate(process):
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)

    def _stderr_reader(self, process):
        try:
            for line in iter(process.stderr.readline, b""):
                text = line.decode("utf-8", "replace").strip()
                with self._lock:
                    if self._process is not process:
                        return
                    self._tail.append(text)
                    if len(self._tail) > 40:
                        self._tail.pop(0)
                    if text.startswith("NV_EVENT ready "):
                        fields = dict(re.findall(r'(\w+)=(\S+)', text))
                        device = self._device_mode
                        t3 = 'CPU' if device == 'cpu' else r'Vulkan\d+'
                        s3gen = 'CPU' if device in ('cpu', 'hybrid') else r'Vulkan\d+'
                        self._ready = bool(re.fullmatch(t3, fields.get('backend', '')))
                        if device != 'gpu' or 's3gen_backend' in fields:
                            self._ready &= bool(re.fullmatch(s3gen, fields.get('s3gen_backend', '')))
                        if device in ('gpu-paced', 'hybrid'):
                            self._ready &= fields.get('gpu_duty') == '50'
                        if not self._ready:
                            self._error = ('Chatterbox nie uruchomił syntezy przez backend Vulkan.'
                                           if device == 'gpu' else
                                           'Chatterbox nie uruchomił wybranego podziału pracy CPU i GPU.')
                        self._ready_event.set()
                    elif text.startswith("NV_EVENT chunk "):
                        samples = re.search(r"\bsamples=(\d+)(?!\S)", text)
                        if samples is None:
                            self._pcm_count_valid = False
                        else:
                            self._expected_pcm_bytes = (self._expected_pcm_bytes or 0) + int(samples[1]) * 2
                    elif text.startswith("NV_EVENT request_done "):
                        self._request_done = True
                        self._request_event.set()
                    elif "truncated=1" in text:
                        self._error = "Chatterbox osiągnął limit tokenów bez zakończenia wypowiedzi"
                if text.startswith("NV_EVENT "):
                    logger.info("Chatterbox pid=%s %s", process.pid, text)
        finally:
            with self._lock:
                if self._process is process:
                    if not self._ready:
                        self._ready_event.set()
                    self._request_event.set()

    def _stdout_reader(self, process):
        while True:
            block = os.read(process.stdout.fileno(), 128 * 1024)
            with self._pcm_changed:
                if self._process is not process:
                    return
                if not block:
                    self._stdout_closed = True
                    self._pcm_changed.notify_all()
                    return
                self._pcm.extend(block)
                self._pcm_last_update = time.monotonic()
                self._pcm_changed.notify_all()

    def _wait_for_pcm(self, epoch):
        with self._pcm_changed:
            expected = self._expected_pcm_bytes if self._pcm_count_valid else None
            if expected is not None:
                self._pcm_changed.wait_for(
                    lambda: (epoch != self._epoch or self._stdout_closed or len(self._pcm) >= expected),
                    timeout=PCM_TIMEOUT_S,
                )
                return expected
        end = time.monotonic() + 0.2
        while time.monotonic() < end:
            with self._lock:
                last_update = self._pcm_last_update
            remaining = end - time.monotonic()
            if last_update is not None and time.monotonic() - last_update >= 0.05:
                break
            time.sleep(max(0, min(0.01, remaining)))
        return None

    def _start(self, expected_epoch, voice_id):
        with self._start_lock:
            with self._lock:
                if expected_epoch != self._epoch:
                    raise RuntimeError("Chatterbox: uruchamianie anulowane")
                if (self._process is not None and self._process.poll() is None
                        and self._ready and self._process_voice == voice_id):
                    return self._process, True
                reference = self.require_component(voice_id)
                previous, self._process = self._process, None
            self._terminate(previous)
            with self._lock:
                if expected_epoch != self._epoch:
                    raise RuntimeError("Chatterbox: uruchamianie anulowane")
                first_chunk, chunk, cfm_steps = _PERFORMANCE_SETTINGS[self._performance_mode]
                device = self._device_mode
                device_flags = []
                if device != 'gpu':
                    device_flags.extend(('--s3gen-n-gpu-layers', '99' if device == 'gpu-paced' else '0'))
                if device in ('gpu-paced', 'hybrid'):
                    device_flags.extend(('--gpu-duty-percent', '50'))
                process = self._popen(
                    [
                        str(self.binary),
                        "--model", str(self.model),
                        "--s3gen-gguf", str(self.s3gen),
                        *(("--ref-dir", str(reference)) if reference is not None else ()),
                        "--language", "pl",
                        "--input-file", "-",
                        "--input-by-line",
                        "--out", "-",
                        "--threads", "2",
                        "--context", "1024",
                        "--n-predict", "512",
                        "--n-gpu-layers", "0" if device == "cpu" else "99",
                        *device_flags,
                        "--seed", "101",
                        "--stream-first-chunk-tokens", first_chunk,
                        "--stream-chunk-tokens", chunk,
                        "--stream-cfm-steps", cfm_steps,
                        "--cfm-steps", cfm_steps,
                        "--cfg-weight", "0.5",
                        "--exaggeration", "0.5",
                        "--temp", "0.8",
                        "--repeat-penalty", "1.2",
                        "--min-p", "0.05",
                        "--top-p", "1",
                        "--top-k", "0",
                        "--crossfade-ms", "0",
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=self._environment(),
                    bufsize=0,
                )
                self._process = process
                self._process_voice = voice_id
                self._ready = False
                self._stdout_closed = False
                self._error = None
                self._tail.clear()
                self._ready_event.clear()
                threading.Thread(target=self._stdout_reader, args=(process,), daemon=True).start()
                threading.Thread(target=self._stderr_reader, args=(process,), daemon=True).start()
            if not self._ready_event.wait(timeout=120):
                tail = " | ".join(self._tail[-8:])
                self.cancel()
                detail = f": {tail}" if tail else ""
                raise RuntimeError(f"Chatterbox nie zgłosił gotowości w 120 s{detail}")
            with self._lock:
                cancelled = expected_epoch != self._epoch
                if not self._ready:
                    exit_code = process.poll()
                    tail = " | ".join(self._tail[-8:])
                    startup_error = self._error
                else:
                    exit_code = None
                    tail = ""
                    startup_error = None
            if cancelled:
                raise RuntimeError("Chatterbox: uruchamianie anulowane")
            if not self._ready:
                self._terminate(process)
                if startup_error:
                    raise RuntimeError(startup_error)
                detail = f": {tail}" if tail else ""
                if exit_code is not None:
                    raise RuntimeError(f"Chatterbox zakończył start (kod {exit_code}){detail}")
                raise RuntimeError(f"Chatterbox nie przygotował modelu i głosu{detail}")
            return process, False

    def prepare(self, voice_id, *, expected_epoch=None):
        epoch = self.request_epoch() if expected_epoch is None else expected_epoch
        with self._synthesis_lock:
            _, self.model_prepare_reused = self._start(epoch, voice_id)

    def synthesize(self, text, *, language, voice_id, speech_rate,
                   noise_scale=None, noise_w_scale=None, expected_epoch=None):
        del noise_scale, noise_w_scale
        if language.lower() not in ("pl", "pl-pl"):
            raise ValueError("Chatterbox obsługuje tu wyłącznie polski")
        if not 0.5 <= speech_rate <= 2.0:
            raise ValueError('Tempo musi mieścić się między 0,5 a 2.')
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Chatterbox: pusty tekst")
        line = " ".join(text.split()) + "\n"
        if not any(character.isalnum() or not character.isascii() for character in line):
            raise ValueError('Chatterbox: brak tekstu do odczytania')

        diagnostic = performance_diagnostics_enabled()
        submitted_at = time.monotonic() if diagnostic else None
        with self._synthesis_lock:
            with self._lock:
                epoch = self._epoch if expected_epoch is None else expected_epoch
                if epoch != self._epoch:
                    raise RuntimeError("Chatterbox: odrzucono spóźnioną operację")
            process, reused = self._start(epoch, voice_id)
            with self._lock:
                if epoch != self._epoch:
                    raise RuntimeError("Chatterbox: odrzucono spóźnioną operację")
                self._pcm.clear()
                self._error = None
                self._pcm_last_update = None
                self._expected_pcm_bytes = None
                self._pcm_count_valid = True
                self._request_done = False
                self._request_event.clear()
            dispatched_at = time.monotonic() if diagnostic else None
            process.stdin.write(line.encode("utf-8"))
            process.stdin.flush()

            started = time.monotonic()
            if not self._request_event.wait(timeout=3600):
                self._discard(process)
                raise RuntimeError("Chatterbox przekroczył czas generowania")
            with self._lock:
                if epoch != self._epoch:
                    raise RuntimeError("Chatterbox: odrzucono spóźniony wynik")
                request_done = self._request_done
                tail = " | ".join(self._tail[-8:])
            if not request_done or process.poll() is not None:
                self._discard(process)
                raise RuntimeError("Chatterbox zakończył działanie: " + tail)
            expected = self._wait_for_pcm(epoch)
            with self._lock:
                if epoch != self._epoch:
                    raise RuntimeError("Chatterbox: odrzucono spóźniony wynik")
                pcm = bytes(self._pcm)
                pcm_at = time.monotonic() if diagnostic else None
                self._pcm.clear()
                error = self._error
            complete = expected is None or len(pcm) == expected
            if not complete:
                self._discard(process)
            if error:
                raise RuntimeError(error)
        if not complete or not pcm or len(pcm) % 2:
            raise RuntimeError("Chatterbox nie zwrócił poprawnego PCM16")
        pcm = stretch_pcm(pcm, RATE, speech_rate)
        with self._lock:
            if epoch != self._epoch:
                raise RuntimeError("Chatterbox: odrzucono spóźniony wynik")
            mode = self._performance_mode
            device = self._device_mode
        finished_at = time.monotonic()
        elapsed = (finished_at - started) * 1000
        audio_ms = len(pcm) / 2 / RATE * 1000
        if diagnostic:
            voice_kind = 'imported' if CUSTOM_ID.fullmatch(voice_id) else voice_id
            performance_event('synthesis', mode=mode, device=device, voice_kind=voice_kind, worker_reused=reused,
                              total_ms=round((finished_at - submitted_at) * 1000, 3),
                              native_ms=round((pcm_at - dispatched_at) * 1000, 3), audio_ms=round(audio_ms, 3))
        return PcmAudio(
            samples=pcm,
            sample_rate=RATE,
            channels=1,
            sample_format="s16le",
            provider_id=CHATTERBOX_ID,
            elapsed_ms=elapsed,
            worker_reused=reused,
            audio_duration_ms=audio_ms,
            pending_limit=1,
        )
