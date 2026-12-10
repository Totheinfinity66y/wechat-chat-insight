"""Build a shareable Windows x64 EXE with the app and its Python runtime embedded."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path, PurePosixPath
import platform
import subprocess
import sys
import tempfile
import tomllib
import zipfile

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

PROJECT = Path(__file__).resolve().parents[1]
RUNTIME = Path(sys.base_prefix)
SITE = 'runtime/Lib/site-packages'


def dependencies(declared: list[str]) -> list[metadata.Distribution]:
    pending = [Requirement(text) for text in declared]
    selected: dict[str, metadata.Distribution] = {}
    while pending:
        requirement = pending.pop()
        if requirement.marker and not requirement.marker.evaluate({'extra': ''}):
            continue
        name = canonicalize_name(requirement.name)
        distribution = metadata.distribution(name)
        if not requirement.specifier.contains(distribution.version, prereleases=True):
            raise ValueError(f'{requirement} is required, found {name}=={distribution.version}')
        if name not in selected:
            selected[name] = distribution
            pending.extend(Requirement(text) for text in distribution.requires or ())
    return [selected[name] for name in sorted(selected)]


def include_package(payload: zipfile.ZipFile, distribution: metadata.Distribution) -> None:
    if not distribution.files:
        raise ValueError(f'The installed {distribution.name} has no RECORD file list')
    root = Path(distribution.locate_file('')).resolve()
    for entry in distribution.files:
        relative = PurePosixPath(entry.as_posix())
        if relative.is_absolute() or {'..', '__pycache__', 'tests'}.intersection(relative.parts):
            continue
        if relative.suffix in {'.pyc', '.pth', '.lib'} or relative.name == 'direct_url.json':
            continue
        path = Path(distribution.locate_file(entry)).resolve()
        if path.is_relative_to(root) and path.is_file():
            payload.write(path, f'{SITE}/{relative}')


def include_runtime(payload: zipfile.ZipFile, vc_runtime: Path) -> None:
    version_dll = f'python{sys.version_info.major}{sys.version_info.minor}.dll'
    for filename in ('python.exe', 'python3.dll', version_dll, 'LICENSE.txt'):
        payload.write(RUNTIME / filename, f'runtime/{filename}')
    crt_files = ('vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll', 'vcomp140.dll')
    for name in crt_files:
        dll = vc_runtime / name
        if not dll.is_file():
            raise FileNotFoundError(f'Microsoft Visual C++ runtime file missing: {dll}')
        payload.write(dll, f'runtime/{name}')

    for directory in ('Lib', 'DLLs'):
        for root, folders, filenames in os.walk(RUNTIME / directory):
            folders[:] = sorted(name for name in folders
                                if name not in {'__pycache__', 'site-packages', 'test'})
            for name in sorted(filenames):
                if name.endswith(('.pyc', '.pyo')):
                    continue
                path = Path(root) / name
                payload.write(path, f'runtime/{path.relative_to(RUNTIME).as_posix()}')


def build(output: Path, vc_runtime: Path) -> Path:
    if sys.platform != 'win32' or platform.machine() != 'AMD64' or sys.maxsize <= 2**32:
        raise ValueError('Build with a 64-bit AMD64 Windows Python 3.11+ runtime.')
    if not (RUNTIME / 'DLLs').is_dir() or not (RUNTIME / 'Lib' / 'encodings').is_dir():
        raise ValueError('Build with a full Windows Python installation and pip-installed dependencies.')
    net = Path(os.environ['SystemRoot']) / 'Microsoft.NET' / 'Framework64' / 'v4.0.30319'
    compiler = net / 'csc.exe'
    if not compiler.is_file():
        raise FileNotFoundError(f'.NET Framework C# compiler not found: {compiler}')

    project = tomllib.loads((PROJECT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    packages = dependencies(project['dependencies'])
    output.mkdir(parents=True, exist_ok=True)
    target = output.resolve() / f'ChatJournal-{project["version"]}-windows-x64.exe'
    app = PROJECT / 'src' / 'wechat_insight'
    with tempfile.TemporaryDirectory(prefix='chat-journal-build-', dir=output) as tmp:
        staging = Path(tmp)
        archive = staging / 'runtime.zip'
        print('Archiving Python, project and dependencies…', flush=True)
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as payload:
            include_runtime(payload, vc_runtime)
            for distribution in packages:
                include_package(payload, distribution)
            for source in sorted(app.glob('*.py')):
                payload.write(source, f'{SITE}/wechat_insight/{source.name}')
            for source in sorted((app / 'static').rglob('*')):
                if source.is_file():
                    relative = source.relative_to(app / 'static').as_posix()
                    payload.write(source, f'{SITE}/wechat_insight/static/{relative}')
            payload.write(PROJECT / 'LICENSE', 'ChatJournal-LICENSE.txt')
            payload.writestr('Runtime-Versions.txt', '\n'.join([
                sys.version.splitlines()[0],
                f'wechat-chat-insight=={project["version"]}',
                *(f'{pkg.name}=={pkg.version}' for pkg in packages),
            ]) + '\n')

        packed = staging / target.name
        print('Compiling the embedded Windows launcher…', flush=True)
        subprocess.run([
            str(compiler), '/nologo', '/target:exe', '/platform:x64', '/optimize+',
            f'/out:{packed}', f'/resource:{archive},ChatJournal.Runtime.zip',
            f'/reference:{net / "System.IO.Compression.dll"}',
            f'/reference:{net / "System.IO.Compression.FileSystem.dll"}',
            str(Path(__file__).with_name('WindowsLauncher.cs')),
        ], check=True)
        packed.replace(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=PROJECT / 'dist')
    parser.add_argument('--vc-runtime', type=Path,
                        default=Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32',
                        help='Directory containing the four x64 Microsoft C++ runtime DLLs')
    args = parser.parse_args()
    target = build(args.out, args.vc_runtime)
    with target.open('rb') as handle:
        checksum = hashlib.file_digest(handle, 'sha256').hexdigest()
    print(f'{target}\n{target.stat().st_size:,} bytes\nSHA-256 {checksum}')


if __name__ == '__main__':
    main()
