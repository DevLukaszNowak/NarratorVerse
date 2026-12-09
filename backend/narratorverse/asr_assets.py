"""Pinned, optional ASR CPU runtime, Whisper small and Parakeet v3 weights."""
import hashlib
import json
from pathlib import Path

from game_optimization_linux.services.narrator_components import (
    NarratorComponentArtifact, NarratorComponentDefinition, NarratorComponentManager,
)

ASR_RUNTIME_ID = 'asr.faster-whisper-runtime'
ASR_MODEL_ID = 'asr.whisper-small'
ASR_VOICE_MODEL_ID = 'asr.dual-voice'
ASR_PARAKEET_ID = 'asr.parakeet-v3'
ASR_ENGINE_MODELS = {'whisper': ASR_MODEL_ID, 'parakeet': ASR_PARAKEET_ID}
ASR_ENGINE_NAMES = {'whisper': 'Whisper Small', 'parakeet': 'Parakeet v3'}
MODEL_COMPONENTS = (ASR_MODEL_ID, ASR_PARAKEET_ID, ASR_VOICE_MODEL_ID)
ASR_RUNTIME_NAME = 'Wspólne środowisko ASR (CPU)'
ASR_COMPONENT_ROLES = {
    ASR_RUNTIME_ID: 'Potrzebne obu modelom rozpoznawania. Zawiera wykrywanie mowy, ONNX Runtime dla Parakeeta '
                    'i CTranslate2 dla Whispera.',
    ASR_MODEL_ID: 'Model rozpoznawania mowy. Działa we wspólnym środowisku ASR.',
    ASR_PARAKEET_ID: 'Model rozpoznawania mowy. Działa we wspólnym środowisku ASR i nie potrzebuje modelu Whisper Small.',
}
ASSETS = json.loads(Path(__file__).with_name('asr_assets.json').read_text(encoding='utf-8'))


def _repository_artifacts(model):
    base = f"https://huggingface.co/{model['repository']}/resolve/{model['revision']}"
    return tuple(
        NarratorComponentArtifact(f'{base}/{name}', file['sha256'], file['size'], name)
        for name, file in model['files'].items()
    )


def asr_component_definitions():
    runtime = ASSETS['runtime']
    model = ASSETS['model']
    parakeet = ASSETS['parakeet']
    runtime_artifacts = tuple(
        NarratorComponentArtifact(wheel['url'], wheel['sha256'], wheel['size'], archive_format='zip')
        for wheel in runtime['wheels'].values()
    )
    model_artifacts = _repository_artifacts(model)
    parakeet_artifacts = _repository_artifacts(parakeet)
    voice_model = ASSETS['voice_model']
    voice_artifacts = tuple(
        NarratorComponentArtifact(file['url'], file['sha256'], file['size'], name)
        for name, file in voice_model.items()
    )
    return (
        NarratorComponentDefinition(
            component_id=ASR_RUNTIME_ID, kind='asr', name=ASR_RUNTIME_NAME,
            license_id='Wiele licencji', runtime_license_id='Wiele licencji',
            attribution='SYSTRAN · faster-whisper z Silero VAD, Microsoft · ONNX Runtime, OpenNMT · CTranslate2 '
                        'i zależności z PyPI', version=runtime['version'],
            download_size_bytes=sum(artifact.size_bytes for artifact in runtime_artifacts),
            artifacts=runtime_artifacts, install_ready=True,
        ),
        NarratorComponentDefinition(
            component_id=ASR_MODEL_ID, kind='asr', name='Model Whisper Small',
            license_id='MIT', artifact_license_id='MIT',
            attribution='OpenAI · Whisper small, konwersja SYSTRAN', version=model['revision'],
            download_size_bytes=sum(artifact.size_bytes for artifact in model_artifacts),
            artifacts=model_artifacts, install_ready=True,
        ),
        NarratorComponentDefinition(
            component_id=ASR_PARAKEET_ID, kind='asr', name='Model Parakeet v3',
            license_id='CC-BY-4.0', artifact_license_id='CC-BY-4.0',
            attribution='NVIDIA · Parakeet TDT 0.6B v3, eksport ONNX INT8 istupakov', version=parakeet['revision'],
            download_size_bytes=sum(artifact.size_bytes for artifact in parakeet_artifacts),
            artifacts=parakeet_artifacts, install_ready=True,
        ),
        NarratorComponentDefinition(
            component_id=ASR_VOICE_MODEL_ID, kind='asr', name='Dobór głosu w ASR',
            license_id='MIT', artifact_license_id='MIT',
            attribution='Syntropic Signal · Bi-LSTM, pyannote · Segmentation 3.0 Q8 (ONNX Community)',
            version='1', download_size_bytes=sum(artifact.size_bytes for artifact in voice_artifacts),
            artifacts=voice_artifacts, install_ready=True,
        ),
    )


def verified_asr_component(components_root, component_id):
    return not asr_component_problem(components_root, component_id)


def asr_component_problem(components_root, component_id):
    """Empty when the installed files are exactly the pinned ones, otherwise the reason for the user."""
    manager = NarratorComponentManager(components_root, definitions=asr_component_definitions())
    manifest = manager._read_manifest(component_id)
    definition = manager._definition(component_id)
    directory = components_root / component_id
    if not manifest or not directory.is_dir() or directory.is_symlink():
        return 'Komponent nie jest zainstalowany.'
    if manifest.get('version') != definition.version:
        return 'Zainstalowana wersja nie pasuje do tej wersji aplikacji. Kliknij Napraw.'
    try:
        allowed = {entry['path'] for entry in manifest['files']}
        if component_id in MODEL_COMPONENTS:
            if not _model_files_match(directory, definition.artifacts, allowed):
                return 'Pliki modelu nie zgadzają się z przypiętymi sumami kontrolnymi. Kliknij Napraw.'
        else:
            expected = [{
                'source_url': file.source_url, 'size': file.size_bytes, 'sha256': file.sha256,
                'archive_format': file.archive_format,
            } for file in definition.artifacts]
            if manifest.get('artifacts') != expected:
                return 'Zainstalowana wersja nie pasuje do tej wersji aplikacji. Kliknij Napraw.'
            if not manager.verify_installed(component_id)[0]:
                return 'Część plików jest uszkodzona lub jej brakuje. Kliknij Napraw.'
        allowed.update(('component.json', '.narratorverse-origin'))
        extra = sorted(path.relative_to(directory).as_posix() for path in directory.rglob('*')
                       if path.is_symlink() or not (path.is_dir() or path.relative_to(directory).as_posix() in allowed))
    except (OSError, KeyError, TypeError, ValueError):
        return 'Nie można sprawdzić plików komponentu. Kliknij Napraw.'
    if extra:
        more = f' i {len(extra) - 1} innych' if len(extra) > 1 else ''
        return f'W katalogu są pliki spoza instalacji, np. {extra[0]}{more}. Kliknij Napraw.'
    return ''


def describe_asr_rows(rows, runtime_ready):
    """Show the role of each ASR part and keep model files apart from the shared runtime they run in."""
    for row in rows:
        component_id = row.get('component_id')
        if component_id not in ASR_COMPONENT_ROLES:
            continue
        row['summary'] = ASR_COMPONENT_ROLES[component_id]
        if component_id == ASR_RUNTIME_ID:
            continue
        row['requires'] = [ASR_RUNTIME_ID]
        if row.get('state') == 'available':
            if runtime_ready:
                row['message'] = 'Pliki zweryfikowane. Działa we wspólnym środowisku ASR.'
            else:
                row['state'] = 'needs_runtime'
                row['message'] = (f'Pliki zweryfikowane. Do uruchomienia potrzebne jest {ASR_RUNTIME_NAME}, '
                                  'które teraz nie działa.')
    return rows


def _model_files_match(directory, artifacts, allowed):
    if allowed != {artifact.target_relative_path for artifact in artifacts}:
        return False
    for artifact in artifacts:
        path = directory / artifact.target_relative_path
        if not path.is_file() or path.is_symlink() or path.stat().st_size != artifact.size_bytes:
            return False
        with path.open('rb') as data:
            if hashlib.file_digest(data, 'sha256').hexdigest() != artifact.sha256:
                return False
    return True
