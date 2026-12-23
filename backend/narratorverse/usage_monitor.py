"""Samples CPU, memory, threads and GPU use of the application's own processes."""
import json
import os
from pathlib import Path
from threading import Event, Thread
import time

TICKS = os.sysconf('SC_CLK_TCK')
PAGE = os.sysconf('SC_PAGE_SIZE')
MAX_LOG_BYTES = 8 * 1024 * 1024
PARTS = (
    ('import', ('-m clone.',)),
    ('verse', ('versetts.worker',)),
    ('ocr', ('narrator_ocr_worker', 'rapidocr_worker', 'tesseract')),
    ('translation', ('narrator_translation_worker', 'quickmt_worker')),
    ('capture', ('gst-launch',)),
    ('speech_recognition', ('asr_worker',)),
    ('interface', ('WebKit', 'bin/narratorverse', 'xdg-dbus-proxy')),
)


def part_of(command):
    return next((name for name, marks in PARTS if any(mark in command for mark in marks)), '')


def _threads(process):
    """CPU ticks of every thread, so that sleeping pool threads are not counted as working."""
    found = {}
    for task in (process / 'task').iterdir():
        try:
            fields = (task / 'stat').read_text().rpartition(')')[2].split()
            found[task.name] = int(fields[11]) + int(fields[12])
        except (OSError, IndexError):
            continue
    return found


def _memory(process):
    try:
        for line in (process / 'smaps_rollup').read_text().splitlines():
            if line.startswith('Pss:'):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return int((process / 'statm').read_text().split()[1]) * PAGE


def _gpu(process):
    clients = {}
    for entry in (process / 'fdinfo').iterdir():
        try:
            text = entry.read_text()
        except OSError:
            continue
        if 'drm-client-id' not in text:
            continue
        fields = {name.strip(): value.split() for name, _, value in (line.partition(':') for line in text.splitlines())}
        clients[fields['drm-client-id'][0]] = (
            sum(int(value[0]) for name, value in fields.items() if name.startswith('drm-engine-')),
            max((int(value[0]) for name, value in fields.items() if name in ('drm-memory-vram', 'drm-resident-vram')), default=0) * 1024)
    return clients


def _card():
    for device in Path('/sys/class/drm').glob('card*/device'):
        try:
            return {'gpu_percent': int((device / 'gpu_busy_percent').read_text()),
                    'vram_mb': round(int((device / 'mem_info_vram_used').read_text()) / 2**20)}
        except (OSError, ValueError):
            continue
    return {}


class UsageSampler:
    def __init__(self, processes=None):
        self._processes = processes or (lambda: [entry for entry in Path('/proc').iterdir() if entry.name.isdigit()])
        self._previous, self._graphics, self._moment = {}, {}, None

    def sample(self):
        now, current, parts = time.monotonic(), {}, {}
        elapsed = None if self._moment is None else max(.001, now - self._moment)
        graphics = {}
        for process in self._processes():
            try:
                command = (process / 'cmdline').read_bytes().replace(b'\0', b' ').decode('utf-8', 'replace')
                if not command:
                    continue
                threads, memory = _threads(process), _memory(process)
            except OSError:
                continue
            try:
                clients = _gpu(process)
            except OSError:
                clients = {}
            current[process.name] = threads
            name = 'pipeline' if process.name == str(os.getpid()) else part_of(command)
            if not name:
                continue
            part = parts.setdefault(name, {'cpu': 0., 'ram_mb': 0., 'threads': 0, 'busy_threads': 0, 'vram_mb': 0., 'gpu': 0.})
            before = self._previous.get(process.name, {})
            spent = [ticks - before.get(thread, ticks if elapsed is None else 0) for thread, ticks in threads.items()]
            part['ram_mb'] += memory / 2**20
            part['threads'] += len(threads)
            part['busy_threads'] += sum(value > 0 for value in spent)
            if elapsed:
                part['cpu'] += 100 * sum(spent) / TICKS / elapsed
            for client, (busy, video_memory) in clients.items():
                if client in graphics:
                    continue
                graphics[client] = busy
                part['vram_mb'] += video_memory / 2**20
                if elapsed and client in self._graphics:
                    part['gpu'] += 100 * (busy - self._graphics[client]) / 1e9 / elapsed
        first = elapsed is None
        self._previous, self._graphics, self._moment = current, graphics, now
        if first:
            return None
        return {name: {key: round(value, 1) for key, value in part.items()} for name, part in parts.items()} | {'card': _card()}


class UsageMonitor:
    def __init__(self, path, state, interval=2.0):
        self._path, self._state, self._interval, self._stopped = Path(path), state, interval, Event()
        self._thread = Thread(target=self._run, name='usage-monitor', daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stopped.set()

    def _run(self):
        sampler = UsageSampler()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        while not self._stopped.wait(self._interval):
            sample = sampler.sample()
            if sample is None:
                continue
            if self._path.exists() and self._path.stat().st_size > MAX_LOG_BYTES:
                self._path.replace(self._path.with_suffix('.1.jsonl'))
            with self._path.open('a', encoding='utf-8') as log:
                log.write(json.dumps({'time': round(time.time(), 1), 'state': self._state(), **sample}) + '\n')
