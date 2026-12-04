"""Build and verify an installable Android APK with the Android SDK and Java 17+."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import zipfile

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / 'android'


def executable(directory: Path, name: str) -> Path:
    suffix = '.exe' if os.name == 'nt' else ''
    path = directory / (name + suffix)
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def run(*args: str | Path) -> None:
    subprocess.run([str(argument) for argument in args], check=True)


def build(sdk: Path, jdk: Path, platform: str, build_tools: str, output: Path) -> Path:
    tools = sdk / 'build-tools' / build_tools
    java = executable(jdk / 'bin', 'java')
    javac = executable(jdk / 'bin', 'javac')
    keytool = executable(jdk / 'bin', 'keytool')
    aapt = executable(tools, 'aapt2')
    zipalign = executable(tools, 'zipalign')
    d8 = tools / 'lib' / 'd8.jar'
    signer = tools / 'lib' / 'apksigner.jar'
    android = sdk / 'platforms' / platform / 'android.jar'
    for dependency in (d8, signer, android):
        if not dependency.is_file():
            raise FileNotFoundError(dependency)

    meta = tomllib.loads((PROJECT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    version = meta['version']
    major, minor, patch = (int(part) for part in version.split('.'))
    version_code = major * 10000 + minor * 100 + patch
    output.mkdir(parents=True, exist_ok=True)
    key = output / '.chatjournal-android-debug.p12'
    if not key.exists():
        run(keytool, '-genkeypair', '-keystore', key, '-storetype', 'PKCS12', '-alias', 'chatjournal',
            '-storepass', 'android', '-keypass', 'android', '-keyalg', 'RSA', '-keysize', '2048',
            '-validity', '10000', '-dname', 'CN=Chat Journal Local Test')
    target = output / f'ChatJournal-{version}-android.apk'

    with tempfile.TemporaryDirectory(prefix='chatjournal-android-') as scratch:
        temp = Path(scratch)
        classes, dex = temp / 'classes', temp / 'dex'
        classes.mkdir()
        dex.mkdir()
        unsigned, aligned, signed = temp / 'unsigned.apk', temp / 'aligned.apk', temp / 'signed.apk'
        run(aapt, 'link', '-I', android, '--manifest', SOURCE / 'AndroidManifest.xml',
            '--version-code', str(version_code), '--version-name', version, '-o', unsigned)
        run(javac, '--release', '8', '-encoding', 'UTF-8', '-classpath', android, '-d', classes,
            *sorted((SOURCE / 'src').rglob('*.java')))
        run(java, '-cp', d8, 'com.android.tools.r8.D8', '--release', '--min-api', '26',
            '--lib', android, '--output', dex, *sorted(classes.rglob('*.class')))
        with zipfile.ZipFile(unsigned, 'a', compression=zipfile.ZIP_DEFLATED) as apk:
            apk.write(dex / 'classes.dex', 'classes.dex')
        run(zipalign, '-f', '4', unsigned, aligned)
        run(java, '-jar', signer, 'sign', '--ks', key, '--ks-key-alias', 'chatjournal',
            '--ks-pass', 'pass:android', '--key-pass', 'pass:android', '--out', signed, aligned)
        run(java, '-jar', signer, 'verify', '--verbose', signed)
        target.write_bytes(signed.read_bytes())
    return target.resolve()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk', type=Path, default=os.environ.get('ANDROID_HOME'))
    parser.add_argument('--jdk', type=Path, default=os.environ.get('JAVA_HOME'))
    parser.add_argument('--platform', default='android-37.0')
    parser.add_argument('--build-tools', default='36.0.0')
    parser.add_argument('--out', type=Path, default=PROJECT / 'dist')
    args = parser.parse_args()
    if args.sdk is None or args.jdk is None:
        parser.error('Specify --sdk and --jdk, or set ANDROID_HOME and JAVA_HOME.')
    print(build(args.sdk, args.jdk, args.platform, args.build_tools, args.out))


if __name__ == '__main__':
    main()
