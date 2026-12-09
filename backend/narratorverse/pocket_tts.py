"""Polish Pocket 6L CPU provider and local voice-state library."""
import hashlib
import json
import os
import re
import select
import struct
import subprocess
import threading
import time
import wave
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from game_optimization_linux.models.narrator import PcmAudio
from .audio_tempo import stretch_pcm

VOICE_ID = re.compile(r'pocket-[0-9a-f]{64}')
MAX_BYTES = 64 * 1024 * 1024


def _validate_state(blob):
    if len(blob) < 8:
        raise ValueError('Niepełny plik stanu Pocket.')
    size = int.from_bytes(blob[:8], 'little')
    if not 0 < size <= min(65536, len(blob)-8):
        raise ValueError('Nieprawidłowy nagłówek safetensors.')
    try:
        data = json.loads(blob[8:8+size])
        spans = []
        frames = None
        for i in range(6):
            layer = f'transformer.layers.{i}.self_attn/'
            for name in ('offset','pad','cache'):
                tensor = data[layer+name]
                shape = tensor['shape']
                if name == 'cache':
                    n = shape[2]
                    if not isinstance(n,int) or not 1 <= n <= 1200 or shape != [2,1,n,16,64] or tensor['dtype'] != 'F32' or frames not in (None,n):
                        raise ValueError
                    frames = n
                    length = n*8192
                else:
                    if shape != [1] or tensor['dtype'] != 'I64':
                        raise ValueError
                    length = 8
                a,b = tensor['data_offsets']
                if type(a) is not int or type(b) is not int or b-a != length:
                    raise ValueError
                spans.append((a,b))
        if len(set(data)-{'__metadata__'}) != 18:
            raise ValueError
        end = 0
        for a,b in sorted(spans):
            if a != end: raise ValueError
            end = b
        if end+size+8 != len(blob): raise ValueError
    except (ValueError, KeyError, TypeError, IndexError, UnicodeError) as error:
        raise ValueError('Wybierz zapisany stan głosu Pocket Polish 6L (.safetensors).') from error


def _atomic(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(content)
            f.flush()
            os.replace(temp,path)
        finally:
            temp.unlink(missing_ok=True)


def _read_packet(pipe, size, cancelled):
    deadline = time.monotonic() + 180
    packet = bytearray()
    while len(packet) < size:
        if cancelled and cancelled():
            raise RuntimeError('Pocket: anulowano.')
        if time.monotonic() >= deadline:
            raise TimeoutError('Pocket: przekroczono czas oczekiwania na odpowiedź.')
        if select.select([pipe], [], [], 0.1)[0]:
            data = os.read(pipe.fileno(), size - len(packet))
            if not data:
                raise RuntimeError('Proces Pocket zakończył pracę przed zwróceniem PCM.')
            packet.extend(data)
    return bytes(packet)


class PocketTtsProvider:
    provider_id = 'pocket'
    default_voice_id = 'pocket-default'
    supports_request_epochs = True

    def __init__(self, custom_dir=None, root=None):
        self.root = Path(root or '/app/share/narratorverse/pocket')
        data = Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')
        self.custom_dir = Path(custom_dir or data/'narratorverse/narrator/pocket')
        self._serial = threading.Lock()
        self._lock = threading.RLock()
        self._epoch = 0
        self._process = None
        self.model_prepare_reused = False

    @property
    def default_voice_path(self):
        return self.root / 'model/default.safetensors'

    def bundled_available(self):
        required = ('bin/python3.14', 'model/config.yaml', 'model/model.safetensors',
                    'model/pl_bpe4000.model', 'model/default.safetensors')
        return all((self.root / path).is_file() for path in required)

    def installed(self):
        return self.bundled_available() and (self.custom_dir/'enabled').is_file()

    @property
    def available(self):
        return self.installed()

    def enable(self):
        if not self.bundled_available(): raise RuntimeError('Brak środowiska lub modelu Pocket w tej paczce.')
        self.custom_dir.mkdir(parents=True,exist_ok=True)
        (self.custom_dir/'enabled').touch()

    def disable(self):
        (self.custom_dir/'enabled').unlink(missing_ok=True)
        self.cancel()

    def voices(self):
        rows = []
        if self.default_voice_path.is_file():
            rows.append({'id': self.default_voice_id, 'name': 'Głos domyślny'})
        for f in sorted(self.custom_dir.glob('pocket-*.name')):
            if VOICE_ID.fullmatch(f.stem) and f.with_suffix('.safetensors').is_file():
                rows.append({'id':f.stem, 'name':f.read_text().strip()})
        return rows

    @property
    def available_voice_ids(self):
        return tuple(v['id'] for v in self.voices()) if self.installed() else ()

    def import_voice(self, path, *, name=None):
        p = Path(path)
        if p.suffix.lower() != '.safetensors' or not p.is_file(): raise ValueError('Wybierz plik .safetensors.')
        with p.open('rb') as f: blob = f.read(MAX_BYTES+1)
        if len(blob)>MAX_BYTES: raise ValueError('Stan głosu przekracza 64 MiB.')
        _validate_state(blob)
        label = (name or p.stem).strip()
        if not label.isprintable() or not 1 <= len(label) <= 120: raise ValueError('Nieprawidłowa nazwa głosu.')
        key = 'pocket-'+hashlib.sha256(blob).hexdigest()
        self.custom_dir.mkdir(parents=True,exist_ok=True)
        _atomic(self.custom_dir/(key+'.safetensors'),blob)
        _atomic(self.custom_dir/(key+'.name'),label.encode())
        return key

    def import_reference(self, source, cancelled=None, *, name=None):
        source = Path(source)
        label = (name or source.stem).strip()
        if not label.isprintable() or not 1 <= len(label) <= 100:
            raise ValueError('Podaj nazwę głosu od 1 do 100 znaków.')
        if source.suffix.lower() != '.wav':
            raise ValueError('Wybierz próbkę WAV PCM.')
        try:
            with wave.open(str(source), 'rb') as wav:
                if (wav.getnchannels() not in (1, 2) or wav.getsampwidth() not in (1, 2, 3, 4)
                        or not 8000 <= wav.getframerate() <= 192000):
                    raise ValueError('Wybierz próbkę WAV PCM w mono lub stereo.')
                if not 3 <= wav.getnframes() / wav.getframerate() <= 30:
                    raise ValueError('Próbka WAV musi mieć od 3 do 30 sekund.')
                wav.setpos(wav.getnframes() - 1)
                if len(wav.readframes(1)) != wav.getnchannels() * wav.getsampwidth():
                    raise ValueError('Plik WAV jest niekompletny.')
        except (wave.Error, EOFError) as error:
            raise ValueError('Wybierz próbkę WAV PCM.') from error
        if not self.installed():
            raise RuntimeError('Włącz Pocket w zakładce Modele.')
        if cancelled is not None and cancelled.is_set():
            return None
        with TemporaryDirectory(prefix='.prepare-', dir=self.custom_dir) as directory:
            destination = Path(directory) / 'voice.safetensors'
            self._encode_reference(source, destination, cancelled)
            if cancelled is not None and cancelled.is_set():
                return None
            return self.import_voice(destination, name=label)

    def _encode_reference(self, source, destination, cancelled):
        env = dict(os.environ, HF_HUB_OFFLINE='1', TORCH_CPP_LOG_LEVEL='ERROR')
        for key in ('PYTHONPATH', 'PYTHONHOME', 'LD_LIBRARY_PATH', 'LD_PRELOAD'):
            env.pop(key, None)
        command = [str(self.root/'bin/python3.14'), '-I', '-B',
                   str(Path(__file__).with_name('pocket_worker.py')),
                   str(self.root/'model/config.yaml'), '--import-wav', str(source), str(destination)]
        with self._serial, TemporaryDirectory(prefix='narratorverse-pocket-log-') as directory:
            with (Path(directory)/'stderr').open('w+b') as errors:
                proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=errors, env=env)
                try:
                    deadline = time.monotonic() + 300
                    while proc.poll() is None:
                        if cancelled is not None and cancelled.wait(.1):
                            return
                        if cancelled is None:
                            time.sleep(.1)
                        if time.monotonic() >= deadline:
                            raise TimeoutError('Przygotowanie głosu Pocket przekroczyło 5 minut.')
                    if proc.returncode:
                        errors.seek(0, 2)
                        errors.seek(max(0, errors.tell() - 1600))
                        detail = errors.read().decode(errors='replace')
                        raise RuntimeError('Nie udało się przygotować głosu Pocket: ' + detail)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()

    def remove_custom_voice(self, voice_id):
        if not VOICE_ID.fullmatch(voice_id): raise ValueError('Nieznany głos Pocket.')
        self.cancel()
        (self.custom_dir/(voice_id+'.name')).unlink(missing_ok=True)
        (self.custom_dir/(voice_id+'.safetensors')).unlink(missing_ok=True)

    def require_component(self, voice_id):
        if not self.installed(): raise RuntimeError('Włącz Pocket w zakładce Modele.')
        if not voice_id or voice_id == self.default_voice_id:
            return self.default_voice_path
        if not VOICE_ID.fullmatch(voice_id):
            raise ValueError('Wybierz zapisany głos Pocket.')
        path = self.custom_dir / (voice_id + '.safetensors')
        if not path.is_file(): raise FileNotFoundError('Brakuje wybranego głosu Pocket.')
        return path

    def request_epoch(self):
        with self._lock: return self._epoch

    @property
    def worker_pid(self):
        with self._lock:
            return self._process.pid if self._process is not None and self._process.poll() is None else 0

    def cancel(self):
        with self._lock:
            self._epoch += 1
            proc,self._process = self._process,None
            if proc and proc.poll() is None: proc.kill()
        if proc: proc.wait()

    close = cancel

    def _exchange(self, voice_id, text, callback, epoch, cancelled):
        path = self.require_component(voice_id)
        with self._serial:
            with self._lock:
                if epoch != self._epoch or (cancelled and cancelled()): raise RuntimeError('Pocket: anulowano.')
                proc = self._process
                reused = proc is not None and proc.poll() is None
                if not reused:
                    env = dict(os.environ, HF_HUB_OFFLINE='1', TORCH_CPP_LOG_LEVEL='ERROR')
                    for key in ('PYTHONPATH','PYTHONHOME','LD_LIBRARY_PATH','LD_PRELOAD'): env.pop(key,None)
                    proc = subprocess.Popen([str(self.root/'bin/python3.14'),'-I','-B',str(Path(__file__).with_name('pocket_worker.py')),str(self.root/'model/config.yaml')], stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env)
                    self._process = proc
            try:
                proc.stdin.write(json.dumps({'voice':str(path),'text':text}).encode()+b'\n')
                proc.stdin.flush()
                while True:
                    head = _read_packet(proc.stdout, 5, cancelled)
                    kind,n = struct.unpack('!cI',head)
                    if n > 4*1024*1024: raise RuntimeError('Nieprawidłowy pakiet PCM.')
                    payload = _read_packet(proc.stdout, n, cancelled)
                    if epoch != self.request_epoch() or (cancelled and cancelled()): raise RuntimeError('Pocket: anulowano.')
                    if kind==b'D': return reused
                    if kind==b'E': raise RuntimeError(payload.decode(errors='replace'))
                    if kind!=b'P' or n%2: raise RuntimeError('Nieprawidłowy strumień Pocket.')
                    callback(payload)
            except BaseException:
                with self._lock:
                    if self._process is proc:
                        self.cancel()
                raise

    def prepare(self, voice_id, *, expected_epoch=None):
        epoch = self.request_epoch() if expected_epoch is None else expected_epoch
        self.model_prepare_reused = self._exchange(voice_id,'',None,epoch,None)

    def synthesize_stream(self, text, *, voice_id, speech_rate=1.0, chunk_callback, cancelled=None, expected_epoch=None, **options):
        if not text.strip(): raise ValueError('Pocket: brak tekstu.')
        if not 0.5 <= speech_rate <= 2: raise ValueError('Pocket: niewłaściwe tempo.')
        epoch = self.request_epoch() if expected_epoch is None else expected_epoch
        pcm = bytearray()
        started = time.monotonic()
        def accept(chunk):
            chunk = stretch_pcm(chunk,24000,speech_rate)
            pcm.extend(chunk)
            chunk_callback(chunk,24000)
        reused = self._exchange(voice_id,text,accept,epoch,cancelled)
        if not pcm: raise RuntimeError('Pocket zwrócił pusty dźwięk.')
        return PcmAudio(bytes(pcm),24000,1,provider_id='pocket',elapsed_ms=(time.monotonic()-started)*1000,worker_reused=reused,audio_duration_ms=len(pcm)/48,pending_limit=1,native_speech_rate=speech_rate)

    def synthesize(self, text, **options):
        return self.synthesize_stream(text,chunk_callback=lambda *_:None,**options)
