"""Pinned CPU runtime for fitting a Supertonic 3 style from a voice sample."""

import hashlib
import json
from pathlib import Path
import platform
import sys

from game_optimization_linux.services.narrator_components import (
    NarratorComponentArtifact, NarratorComponentDefinition, NarratorComponentManager,
)

MATCH_COMPONENT_ID = 'tts.supertonic3-match'
ASSETS = json.loads(Path(__file__).with_name('supertonic_match_assets.json').read_text(encoding='utf-8'))


def match_platform_supported():
    return (sys.platform == 'linux' and platform.machine() == 'x86_64'
            and sys.implementation.name == 'cpython' and sys.version_info[:2] == (3, 13)
            and 't' not in sys.abiflags)


def match_component():
    wheels = tuple(
        NarratorComponentArtifact(
            wheel['url'], wheel['sha256'], wheel['size'], archive_format='zip',
            **{key: wheel[key] for key in ('archive_max_files', 'archive_max_bytes') if key in wheel},
        )
        for wheel in ASSETS['wheels'].values()
    )
    files = tuple(
        NarratorComponentArtifact(asset['url'], asset['sha256'], asset['size'], name)
        for name, asset in ASSETS['files'].items()
    )
    artifacts = wheels + files
    supported = match_platform_supported()
    return NarratorComponentDefinition(
        component_id=MATCH_COMPONENT_ID,
        kind='tts',
        name='Supertonic 3: dopasowanie głosu (eksperymentalne, CPU)',
        license_id='Wiele licencji',
        runtime_license_id='Wiele licencji, w tym GPL-3.0-or-later (Parselmouth)',
        artifact_license_id='Apache-2.0 (ECAPA), OpenRAIL-M (style Supertonic 3)',
        attribution='PyTorch · SpeechBrain · Parselmouth · Supertone',
        version=ASSETS['version'],
        download_size_bytes=sum(artifact.size_bytes for artifact in artifacts),
        artifacts=artifacts,
        install_ready=supported,
        message='' if supported else 'Komponent wymaga systemu Linux x86_64 i CPythona 3.13.',
    )


def match_runtime_present(root):
    root = Path(root)
    return (match_platform_supported() and root.is_dir() and not root.is_symlink()
            and (root / 'component.json').is_file()
            and all((root / path).is_file() for path in ASSETS['required_paths']))


def verify_match_runtime(root):
    root = Path(root)
    if root.name != MATCH_COMPONENT_ID or not match_runtime_present(root):
        return False
    definition = match_component()
    manager = NarratorComponentManager(root.parent, definitions=(definition,))
    try:
        if (root / 'component.json').is_symlink():
            return False
        manifest = manager._read_manifest(MATCH_COMPONENT_ID)
        if not manifest or manifest.get('version') != definition.version:
            return False
        expected_artifacts = [
            {'source_url': item.source_url, 'size': item.size_bytes, 'sha256': item.sha256,
             'archive_format': item.archive_format}
            for item in definition.artifacts
        ]
        if manifest.get('artifacts') != expected_artifacts:
            return False
        files = manifest['files']
        inventory = json.dumps(files, sort_keys=True, separators=(',', ':')).encode('utf-8')
        if hashlib.sha256(inventory).hexdigest() != ASSETS['inventory_sha256']:
            return False
        allowed = {entry['path'] for entry in files}
        allowed.update(('component.json', '.narratorverse-origin'))
        for path in root.rglob('*'):
            if path.is_symlink() or (not path.is_dir() and path.relative_to(root).as_posix() not in allowed):
                return False
        return manager.verify_installed(MATCH_COMPONENT_ID)[0]
    except (OSError, KeyError, TypeError, ValueError):
        return False
