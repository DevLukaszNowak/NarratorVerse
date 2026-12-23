"""Własny głos VerseTTS: próbka z oceną, decyzja użytkownika, nauka na CPU w osobnej grupie procesów."""
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from threading import Event, Lock, Thread
from uuid import uuid4

from .addons import VOICE_TRAINING_ID
from .asr_assets import ASR_MODEL_ID, ASR_RUNTIME_ID, verified_asr_component

SHARE = Path('/app/share/narratorverse')
BUSY = ('choosing', 'sample', 'learning', 'saving')
SAMPLE_FILES = ('fragmenty', 'wzorce.json', 'probka.wav', 'oryginal.wav', 'raport.json')
LISTEN_BYTES = 30 * 24000 * 2


class VerseVoice:
    def __init__(self, folder, components, choose, changed=lambda: None, share=SHARE, threads=None):
        self.folder, self.components, self.share = Path(folder), Path(components), Path(share)
        self.work = self.folder / 'praca'
        self.choose, self.changed = choose, changed
        self.threads = threads or max(1, min(4, (os.cpu_count() or 2) // 2))
        self._lock = Lock()
        self._process = None
        self._cancelled = Event()
        self._held = False
        self._claim = self._thread = None
        self._reset()
        if self.work.is_dir() and self._own():
            self._restore()
            if self.state == 'idle':
                self._leave()

    def _reset(self):
        self.id, self.name, self.state, self.stage = uuid4().hex, '', 'idle', ''
        self.done = self.total = 0
        self.error, self.voice_id, self.report, self.result = '', '', None, None

    def _restore(self):
        """Próbka oceniona przed zamknięciem aplikacji czeka na decyzję, a przeczytane zdania nie przepadają."""
        try:
            task = json.loads((self.work / 'zadanie.json').read_text())
            if task.get('voice') and (self.folder / task['voice']).is_dir():
                return self._wipe()
            self.name = task['name']
            self.report = json.loads((self.work / 'raport.json').read_text())
        except (OSError, ValueError, KeyError, TypeError):
            self._reset()
            return
        self.state = 'review'

    def _own(self):
        """Folder pracy należy do jednego okna aplikacji, od wyboru nagrania do gotowego głosu albo rezygnacji."""
        if self._claim is None:
            self.folder.mkdir(parents=True, exist_ok=True)
            claim = (self.folder / '.zajete').open('w')
            try:
                fcntl.flock(claim, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                claim.close()
                return False
            self._claim = claim
        return True

    def _leave(self):
        if self._claim is not None:
            self._claim.close()
            self._claim = None

    @property
    def available(self):
        return (self.share / 'verse/clone/job.py').is_file()

    @property
    def kit(self):
        return self.components / VOICE_TRAINING_ID

    @property
    def busy(self):
        return self.state in BUSY

    def view(self):
        return {'id': self.id, 'state': self.state, 'name': self.name, 'stage': self.stage, 'done': self.done, 'total': self.total,
                'held': self._held, 'error': self.error, 'voice_id': self.voice_id,
                'report': self.report, 'result': self.result, 'started': (self.work / 'zdania').is_dir() if self.state == 'review' else False}

    def start(self, name):
        self._require()
        taken = self._claim is None
        if not self._own():
            raise RuntimeError('Inne okno aplikacji ma rozpoczęty głos VerseTTS. Dokończ go tam albo zamknij tamto okno.')
        if taken and self.work.is_dir():
            self._restore()
            if self.state == 'review':
                raise RuntimeError(f'Jest niedokończony głos „{self.name}”. Dokończ go albo wybierz inne nagranie.')
        self._reset()
        self.name = name
        self._run('choosing', self._sample)
        return self.id

    def learn(self):
        self._require()
        if self.state != 'review' or not self.report or not self.report.get('mozna'):
            raise RuntimeError('Najpierw przygotuj próbkę, która nadaje się do nauki.')
        self.error = ''
        self._run('learning', self._learn)

    def _require(self):
        if self.busy:
            raise RuntimeError('Tworzenie głosu VerseTTS jest w toku.')
        if not self.available:
            raise RuntimeError('Brak plików nauki głosu w tej paczce. Zaktualizuj aplikację.')
        if not (self.kit / 'component.json').is_file():
            raise RuntimeError('Pobierz dodatek „Tworzenie głosów VerseTTS” w zakładce Modele.')

    def cancel(self):
        with self._lock:
            if self.state not in ('choosing', 'sample', 'learning'):
                return False
            self._cancelled.set()
            self._signal(signal.SIGKILL)
            return True

    def discard(self):
        if self.busy:
            raise RuntimeError('Najpierw przerwij tworzenie głosu.')
        if self._claim is not None:
            self._wipe()
            self._leave()
        self._reset()

    def forget(self, voice_id):
        if self.voice_id == voice_id:
            self._reset()

    def hold(self, wanted):
        """Nauka ustępuje miejsca czytaniu i wraca po nim."""
        with self._lock:
            if self.state not in ('sample', 'learning'):
                self._held = False
            elif wanted != self._held:
                self._held = wanted
                self._signal(signal.SIGSTOP if wanted else signal.SIGCONT)

    def close(self):
        self.cancel()
        if self._thread is not None:
            self._thread.join(15)

    def sample(self, which):
        if which not in ('probka', 'oryginal') or self.state not in ('review', 'learning'):
            raise ValueError('Brak próbki do odsłuchu.')
        data = (self.work / f'{which}.wav').read_bytes()
        return data[44:44 + LISTEN_BYTES]

    def _signal(self, kind):
        if self._process is not None:
            try:
                os.killpg(self._process.pid, kind)
            except ProcessLookupError:
                pass

    def _note(self, **task):
        part = self.work / 'zadanie.tmp'
        part.write_text(json.dumps(task, ensure_ascii=False))
        part.replace(self.work / 'zadanie.json')

    def _wipe(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def _run(self, state, target):
        self._held = False
        self._cancelled.clear()
        self.state, self.stage, self.done, self.total = state, '', 0, 0
        self._thread = Thread(target=self._guard, args=(target,), daemon=True, name='narratorverse-verse-voice')
        self._thread.start()

    def _guard(self, target):
        try:
            state, error = target(), ''
        except Exception as problem:
            state, error = 'error', str(problem)
        if self._cancelled.is_set() or state == 'error':
            state = 'review' if self.report and self.report.get('mozna') else 'idle' if self._cancelled.is_set() else 'error'
            error = '' if self._cancelled.is_set() else error
            if state != 'review':
                self._wipe()
        if state != 'review':
            self._leave()
        self.error, self.state = error, state
        self.changed()

    def _sample(self):
        source = self.choose(self._cancelled)
        if source is None:
            self._cancelled.set()
            return 'idle'
        self.state = 'sample'
        self._wipe()
        self.work.mkdir(mode=0o700)
        self._note(name=self.name)
        self.report = self._job('probka', source=str(source))
        return 'review'

    def _learn(self):
        shutil.rmtree(self.work / 'glos', ignore_errors=True)
        result = self._job('glos', source='')
        voice = 'verse-' + uuid4().hex[:24]
        home, ready = self.folder / voice, self.work / 'glos'
        with self._lock:
            if self._cancelled.is_set():
                return 'review'
            self.state = 'saving'
        source = ready / 'zrodlo'
        source.mkdir()
        for name in SAMPLE_FILES:
            shutil.copytree(self.work / name, source / name) if (self.work / name).is_dir() else shutil.copy2(self.work / name, source / name)
        for name in ('fragmenty/fragmenty.json', 'wzorce.json'):
            (source / name).write_text((source / name).read_text().replace(str(self.work), str(home / 'zrodlo')))
        for path in ready.iterdir():
            if path.is_symlink() and (path.name == 'vocos.onnx' or path.resolve().is_relative_to(self.kit.resolve())):
                target = path.resolve()
                path.unlink()
                shutil.copy2(target, path)
        (ready / 'meta.json').write_text(json.dumps({'name': self.name, 'created': datetime.now().isoformat(timespec='seconds'),
                                                     'grade': self.report['ocena'], **result}, ensure_ascii=False, indent=1))
        self._note(name=self.name, voice=voice)
        ready.rename(home)
        self._wipe()
        self.result, self.voice_id, self.report = result, voice, None
        return 'done'

    def _learning_files(self, folder, model):
        """The kit leaves out what the voice engine already has."""
        shutil.copytree(self.kit / 'nauka', folder, copy_function=os.symlink)
        for path in model.iterdir():
            if not (folder / 'base' / path.name).exists():
                (folder / 'base' / path.name).symlink_to(path)
        return folder

    def _job(self, kind, source):
        for component, name in ((ASR_RUNTIME_ID, 'środowisko ASR'), (ASR_MODEL_ID, 'model Whisper Small')):
            if not verified_asr_component(self.components, component):
                raise RuntimeError(f'Zainstaluj albo napraw {name} w zakładce Modele. VerseTTS sprawdza nim próbkę i wymowę.')
        verse = self.share / 'verse'
        scratch = self.work / 'tmp'
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir()
        nauka = self._learning_files(scratch / 'nauka', verse / 'versetts/model')
        settings = self.work / 'ustawienia.json'
        settings.write_text(json.dumps({
            'zadanie': kind, 'source': source, 'folder': str(self.work), 'voice': str(self.work / 'glos'), 'threads': self.threads,
            'texts': str(verse / 'clone/zdania.json'), 'judge': str(nauka / 'judge.onnx'),
            'reverb': str(self.kit / 'reverb/audiocpp_server'), 'reverb_model': str(self.kit / 'reverb/reverb-tts-q8_0.gguf'),
            'words': [sys.executable, '-I', '-S', '-B', str(verse / 'clone/words.py'), str(self.components / ASR_RUNTIME_ID),
                      str(self.components / ASR_MODEL_ID), str(self.threads)],
            'models': {'music': str(nauka / 'music.onnx'), 'noise': str(nauka / 'noise'), 'segments': str(nauka / 'segments.onnx'),
                       'base': str(nauka / 'base'), 'ffmpeg': 'ffmpeg', 'threads': self.threads}}, ensure_ascii=False))
        env = {key: value for key, value in os.environ.items() if key not in ('PYTHONHOME', 'LD_LIBRARY_PATH', 'LD_PRELOAD')}
        packages = [path for path in sys.path if path.endswith('site-packages')]
        env.update(PYTHONPATH=os.pathsep.join([str(verse), str(self.kit), *packages]), PYTHONDONTWRITEBYTECODE='1',
                   VERSETTS_CLONE=str(nauka), TMPDIR=str(scratch), OMP_NUM_THREADS=str(self.threads), CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1')
        with (self.work / 'dziennik.log').open('ab') as log:
            with self._lock:
                if self._cancelled.is_set():
                    raise RuntimeError('Przerwano.')
                self._process = process = subprocess.Popen(
                    [sys.executable, '-m', 'clone.job', str(settings)], cwd=str(verse), env=env,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, start_new_session=True)
                if self._held:
                    self._signal(signal.SIGSTOP)
            result = error = None
            try:
                for line in process.stdout:
                    message = json.loads(line)
                    if 'etap' in message:
                        self.stage, self.done, self.total = message['etap'], message['ile'], message['z']
                    result, error = message.get('wynik', result), message.get('blad', error)
            finally:
                with self._lock:
                    self._signal(signal.SIGKILL)
                    process.wait()
                    process.stdout.close()
                    self._process = None
                shutil.rmtree(scratch, ignore_errors=True)
        if error or result is None:
            raise RuntimeError(error or 'Proces przygotowania głosu niespodziewanie się zakończył. Możliwe, że zabrakło pamięci.')
        return result
