"""Checks whether the downloaded Chatterbox can run on this computer."""
import json
import logging
from pathlib import Path
import subprocess
import sys

from .addons import CHATTERBOX_COMPONENT

FILES = ('bin/tts-cli', 'lib/libggml.so.0', 'lib/libggml-base.so.0', 'lib/libggml-cpu.so.0', 'lib/libggml-vulkan.so.0',
         'models/t3-v3-q8_0.gguf', 'models/s3gen-mtl-q8_0.gguf')
CPUINFO = Path('/proc/cpuinfo')
CPU_FLAGS = ('sse4_2', 'avx', 'f16c', 'fma', 'avx2', 'bmi2')
logger = logging.getLogger(__name__)


def _missing_cpu_flags():
    try:
        text = CPUINFO.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ()
    for line in text.splitlines():
        if line.startswith('flags'):
            present = set(line.partition(':')[2].split())
            return tuple(flag for flag in CPU_FLAGS if flag not in present)
    return ()


def _probe_driver(root, environment):
    program_ready = False
    try:
        program = subprocess.run([str(root / 'bin/tts-cli'), '--help'], env=environment, capture_output=True, text=True, timeout=8, check=False)
        if program.returncode != 0:
            logger.warning('Chatterbox executable probe returned %s: %s', program.returncode, program.stderr[-1200:])
            return 'Program Chatterbox nie uruchamia się na tym komputerze.', False
        program_ready = True
        probe = subprocess.run([sys.executable, '-I', '-S', '-B', str(Path(__file__).with_name('chatterbox_vulkan_probe.py')),
                                str(root / 'lib/libggml-vulkan.so.0')], env=environment, capture_output=True, text=True, timeout=15, check=False)
        if probe.returncode == 0:
            device = json.loads(probe.stdout)['device']
            if isinstance(device, str) and device.strip():
                return '', True
            if device is None:
                return 'Program nie widzi karty graficznej z Vulkan. Sprawdź jej sterownik.', True
        logger.warning('Chatterbox Vulkan probe returned %s: %s', probe.returncode, probe.stderr[-1200:])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        logger.warning('Chatterbox Vulkan probe failed: %s', error)
    return 'Nie udało się uruchomić Vulkan. Sprawdź sterownik karty graficznej.', program_ready


def chatterbox_status(root, environment):
    """Problems with the graphics card and, separately, with the processor; empty when there are none."""
    if not all((root / name).is_file() for name in FILES):
        missing = 'Pobierz Chatterbox w zakładce Modele.'
        return {'component_id': CHATTERBOX_COMPONENT, 'downloaded': False, 'gpu_problem': missing, 'cpu_problem': missing}
    gpu_problem, program_ready = _probe_driver(root, environment)
    flags = _missing_cpu_flags()
    cpu_problem = gpu_problem if not program_ready else (
        f'Procesor nie obsługuje instrukcji {", ".join(flag.upper().replace("_", ".") for flag in flags)}, '
        'których Chatterbox potrzebuje do obliczeń na CPU. Wybierz tryb z kartą graficzną.' if flags else '')
    return {'component_id': CHATTERBOX_COMPONENT, 'downloaded': True, 'gpu_problem': gpu_problem, 'cpu_problem': cpu_problem}
