"""Isolated ASR process configuration, without imports of inference libraries."""
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread

from game_optimization_linux import config
from .asr_assets import (ASR_ENGINE_MODELS, ASR_ENGINE_NAMES, ASR_RUNTIME_ID, ASR_VOICE_MODEL_ID,
                         asr_component_problem, verified_asr_component)

MAX_LINE = 256 * 1024
WORKER = Path(__file__).with_name('asr_worker.py').resolve()
ASR_SOURCE_LANGUAGES = ('en', 'es')
ASR_ENGINES = tuple(ASR_ENGINE_MODELS)


def asr_source_language(value):
    if value not in ASR_SOURCE_LANGUAGES:
        raise ValueError('Wybierz język mowy: angielski lub hiszpański.')
    return value


def asr_engine(value):
    if value not in ASR_ENGINES:
        raise ValueError('Wybierz model rozpoznawania: Whisper Small lub Parakeet v3.')
    return value


def is_own_stream(stream, own_pids):
    metadata = ' '.join([stream.application_name, stream.application_binary,
                         stream.application_id]).casefold()
    return str(stream.pid) in own_pids or any(name in metadata for name in
        ('narratorverse', 'piper', 'lektorpl'))


def clean_environment(environment):
    return {k:v for k,v in environment.items() if k not in {
        'PYTHONPATH','LD_LIBRARY_PATH','LD_PRELOAD','PYTHONHOME','VIRTUAL_ENV',
        'HSA_OVERRIDE_GFX_VERSION','PULSE_SERVER','PULSE_COOKIE','QT_PLUGIN_PATH',
        'QT_QPA_PLATFORM_PLUGIN_PATH'}}


def worker_environment(*, legacy=False):
    environment = clean_environment(os.environ)
    if not legacy:
        environment.update({name: os.environ[name] for name in ('PULSE_SERVER', 'PULSE_COOKIE')
                            if name in os.environ})
    environment.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    return environment


def _local_command(*arguments):
    return [sys.executable, '-I', '-S', '-B', '-u', str(WORKER), *arguments]


def _legacy_command(python, model, *arguments):
    python, model = Path(python), Path(model)
    if not python.is_absolute() or not model.is_absolute():
        raise ValueError('Ścieżki środowiska i modelu ASR muszą być absolutne')
    if not python.is_file() or not (model / 'model.bin').is_file():
        raise RuntimeError('Brak lokalnego Whisper small lub osobnego środowiska ASR. Niczego nie pobrano automatycznie.')
    command = [str(python), '-I', '-B', '-u', str(WORKER),
               '--model', str(model), *arguments]
    if Path('/.flatpak-info').exists():
        # Host Python is intentionally isolated from the application's CT2/Qt ABI.
        unset = [f'--unset-env={name}' for name in os.environ if name not in clean_environment(os.environ)]
        return ['flatpak-spawn', '--host', '--watch-bus', *unset, *command]
    return command


def _legacy_paths():
    python = os.environ.get('NARRATORVERSE_ASR_PYTHON')
    model = os.environ.get('NARRATORVERSE_ASR_MODEL')
    if python and model:
        return python, model
    return None


def legacy_asr_requested():
    return _legacy_paths() is not None


def worker_command(*arguments, engine='whisper'):
    engine = asr_engine(engine)
    if legacy := _legacy_paths():
        if engine != 'whisper':
            raise RuntimeError('Parakeet v3 działa tylko z modelem zainstalowanym w Komponentach.')
        return _legacy_command(*legacy, *arguments)
    if '--list' in arguments:
        return _local_command(*arguments)
    root = config.NARRATOR_COMPONENTS_DIR
    model = ASR_ENGINE_MODELS[engine]
    if not verified_asr_component(root, ASR_RUNTIME_ID):
        raise RuntimeError('Zainstaluj lub napraw wspólne środowisko ASR w Komponentach.')
    if not verified_asr_component(root, model):
        raise RuntimeError(f'Zainstaluj lub napraw model {ASR_ENGINE_NAMES[engine]} w Komponentach.')
    return _local_command('--runtime', str(root / ASR_RUNTIME_ID),
                          '--model', str(root / model), '--engine', engine, *arguments)


PROBE_TIMEOUT_S = 60
_passed_probe = {}


def asr_runtime_status():
    """(available, reason). A passed probe is remembered until the installed runtime changes."""
    root = config.NARRATOR_COMPONENTS_DIR
    if problem := asr_component_problem(root, ASR_RUNTIME_ID):
        return False, problem
    try:
        manifest = (root / ASR_RUNTIME_ID / 'component.json').stat()
    except OSError:
        return False, 'Komponent nie jest zainstalowany.'
    key = (str(root), manifest.st_ino, manifest.st_mtime_ns, manifest.st_size)
    if _passed_probe.get(str(root)) == key:
        return True, ''
    try:
        result = subprocess.run(_local_command('--runtime', str(root / ASR_RUNTIME_ID), '--probe'),
                                env=worker_environment(), capture_output=True, text=True,
                                timeout=PROBE_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return False, (f'Próbne uruchomienie środowiska nie skończyło się w {PROBE_TIMEOUT_S} s. '
                       'Kliknij Odśwież, aby sprawdzić ponownie.')
    except (OSError, subprocess.SubprocessError) as error:
        return False, f'Nie można uruchomić próby środowiska: {error}'
    try:
        answer = json.loads((result.stdout.strip().splitlines() or [''])[-1])
    except ValueError:
        answer = {}
    if result.returncode == 0 and answer == {'ready': True}:
        _passed_probe[str(root)] = key
        return True, ''
    detail = answer.get('error') if isinstance(answer, dict) else None
    detail = detail or (result.stderr.strip().splitlines() or [f'kod wyjścia {result.returncode}'])[-1]
    print(f'NarratorVerse ASR: próba środowiska nie powiodła się: {detail}', file=sys.stderr, flush=True)
    return False, f'Pliki są poprawne, ale środowisko nie uruchomiło się: {detail[:300]}'


def asr_runtime_available():
    return asr_runtime_status()[0]


def list_applications():
    result = subprocess.run(worker_command('--list'), env=worker_environment(legacy=legacy_asr_requested()),
                            capture_output=True, text=True, timeout=12, check=False)
    if result.returncode:
        raise RuntimeError('Nie można odczytać strumieni ASR: ' + (result.stderr or result.stdout)[-1500:])
    rows = json.loads(result.stdout)
    if not isinstance(rows, list):
        raise RuntimeError('Nieprawidłowa lista audio')
    return rows


class AsrProcess:
    """One inference child; EOF cancels capture, bounded output and explicit errors."""
    def __init__(self):
        self.process = None
        self.lock = Lock()

    def start(self, selection, preset, callback, *, language='en', voice_selection=False, engine='whisper'):
        language = asr_source_language(language)
        engine = asr_engine(engine)
        with self.lock:
            if self.process is not None:
                raise RuntimeError('Poprzedni proces ASR nie został zamknięty')
            arguments=('--diagnostics',) if os.environ.get('NARRATORVERSE_ASR_DIAGNOSTICS')=='1' else ()
            root = config.NARRATOR_COMPONENTS_DIR
            if voice_selection and verified_asr_component(root, ASR_VOICE_MODEL_ID):
                arguments += ('--voice-model', str(root / ASR_VOICE_MODEL_ID))
            process = subprocess.Popen(worker_command('--preset', preset, '--language', language, *arguments,
                                                      engine=engine),
                env=worker_environment(legacy=legacy_asr_requested()), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1)
            self.process = process
        try:
            process.stdin.write(json.dumps(selection) + '\n')
            process.stdin.flush()
        except Exception:
            self.stop()
            raise

        def read():
            failed = False
            try:
                while True:
                    line = process.stdout.readline(MAX_LINE + 1)
                    if not line:
                        break
                    if len(line) > MAX_LINE:
                        raise RuntimeError('Zbyt duży wynik ASR')
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError('Nieprawidłowy wynik ASR')
                    failed |= row.get('kind') == 'error'
                    callback(row)
                code = process.wait(timeout=3)
                if not failed:
                    callback({'kind':'error', 'message':f'Proces ASR zakończył pracę ({code}). Wybierz strumień ponownie.'})
            except Exception as error:
                callback({'kind':'error','message':str(error)})
            finally:
                process.stdout.close()
        Thread(target=read, daemon=True, name='narratorverse-asr-output').start()

    def stop(self):
        with self.lock:
            process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()  # Cancellation signal; allows capture's finally to run.
        except OSError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
