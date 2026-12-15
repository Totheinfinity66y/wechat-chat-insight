"""Pre-release gate for the Windows EXE.

Runs, in order:

1. the full pytest suite;
2. the packaged EXE build (``packaging/build_windows.py``);
3. ``EXE --diagnose --no-open`` and validates that stdout is legal JSON with
   the expected version/fields and that no jieba ``SyntaxWarning`` appears;
4. ``EXE --demo --no-open --port 0`` and polls ``/api/health``.

Every step is written to ``pre-release-report.json``; the process exits non-zero
on the first failed gate.  ``--skip-build`` / ``--exe`` let you re-check an
already built EXE without rebuilding.
"""
from __future__ import annotations

import argparse
import json
import queue
import re
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PYTHON = Path(sys.executable)


def project_version() -> str:
    data = tomllib.loads((PROJECT / 'pyproject.toml').read_text(encoding='utf-8'))
    return str(data['project']['version'])


def _result(name: str, ok: bool, detail: dict) -> dict:
    return {'name': name, 'ok': bool(ok),
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            **detail}


def run_pytest(extra: list[str] | None = None) -> dict:
    started = time.monotonic()
    command = [str(PYTHON), '-m', 'pytest', *(extra or [])]
    proc = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    output = (proc.stdout or '') + (proc.stderr or '')
    match = re.search(r'(\d+) passed', output)
    passed = int(match.group(1)) if match else 0
    failed = re.findall(r'(\d+) failed', output)
    detail = {'command': subprocess.list2cmdline(command), 'returncode': proc.returncode,
              'passed': passed, 'failed': int(failed[0]) if failed else 0,
              'duration_s': round(time.monotonic() - started, 2),
              'tail': output.strip().splitlines()[-25:]}
    return _result('pytest', proc.returncode == 0 and passed > 0, detail)


def build_exe() -> tuple[Path | None, dict]:
    started = time.monotonic()
    command = [str(PYTHON), str(PROJECT / 'packaging' / 'build_windows.py')]
    proc = subprocess.run(command, cwd=PROJECT, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    output = (proc.stdout or '') + (proc.stderr or '')
    target = None
    for line in output.splitlines():
        if line.strip().lower().endswith('.exe'):
            candidate = Path(line.strip())
            if candidate.is_file():
                target = candidate
    detail = {'command': subprocess.list2cmdline(command), 'returncode': proc.returncode,
              'exe': str(target) if target else None,
              'duration_s': round(time.monotonic() - started, 2),
              'tail': output.strip().splitlines()[-15:]}
    return target, _result('build', proc.returncode == 0 and target is not None, detail)


def expected_exe(version: str) -> Path:
    return PROJECT / 'dist' / f'ChatJournal-{version}-windows-x64.exe'


def _json_from_stdout(stdout: str) -> dict | None:
    """The launcher may print benign lines; take the JSON object in stdout."""
    start = stdout.find('{')
    if start < 0:
        return None
    try:
        return json.loads(stdout[start:])
    except ValueError:
        return None


def check_diagnose(exe: Path, version: str, timeout: int = 300) -> dict:
    started = time.monotonic()
    command = [str(exe), '--diagnose', '--no-open']
    try:
        proc = subprocess.run(command, capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired as error:
        return _result('diagnose', False, {
            'command': subprocess.list2cmdline(command), 'error': 'timeout',
            'duration_s': round(time.monotonic() - started, 2),
            'stdout': (error.stdout or '')[-2000:], 'stderr': (error.stderr or '')[-2000:]})
    stdout, stderr = proc.stdout or '', proc.stderr or ''
    payload = _json_from_stdout(stdout)
    problems = []
    if proc.returncode != 0:
        problems.append(f'退出码 {proc.returncode}')
    if payload is None:
        problems.append('stdout 不是合法 JSON')
    else:
        if payload.get('format') != 'chat-journal-diagnostics-v1':
            problems.append('format 字段不正确')
        if payload.get('app', {}).get('version') != version:
            problems.append(f"版本不是 {version}")
        if {'discovery', 'profiles', 'log'} - set(payload):
            problems.append('缺少 discovery/profiles/log 字段')
        if 'wechat' not in (payload.get('discovery') or {}):
            problems.append('discovery 中没有 wechat')
    if 'SyntaxWarning' in stderr or 'jieba' in stderr.lower():
        problems.append('stderr 出现 jieba / SyntaxWarning 警告')
    detail = {'command': subprocess.list2cmdline(command), 'returncode': proc.returncode,
              'version': payload.get('app', {}).get('version') if payload else None,
              'problems': problems, 'duration_s': round(time.monotonic() - started, 2),
              'stdout_head': stdout[:400], 'stderr_tail': stderr.strip().splitlines()[-10:]}
    return _result('diagnose', not problems, detail)


def _stream(handle, sink: queue.Queue) -> None:
    try:
        for line in handle:
            sink.put(line.rstrip('\n'))
    finally:
        sink.put(None)


def _stop_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == 'win32':
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                       capture_output=True, text=True)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()


def check_demo_health(exe: Path, timeout: int = 180) -> dict:
    """Start the EXE in demo mode, read its URL, and GET /api/health."""
    started = time.monotonic()
    command = [str(exe), '--demo', '--no-open', '--port', '0']
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace', bufsize=1)
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=_stream, args=(proc.stdout, lines), daemon=True).start()
    url = None
    output: list[str] = []
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = lines.get(timeout=2)
            except queue.Empty:
                if proc.poll() is not None:
                    break
                continue
            if line is None:
                break
            output.append(line)
            match = re.search(r'https?://[^\s]+', line)
            if match and not url:
                url = match.group(0)
                break
        if url is None:
            return _result('demo_health', False, {
                'command': subprocess.list2cmdline(command),
                'error': '没有从启动输出中找到服务地址',
                'output_tail': output[-20:],
                'duration_s': round(time.monotonic() - started, 2)})
        with urllib.request.urlopen(url.rstrip('/') + '/api/health', timeout=30) as response:
            health = json.load(response)
        detail = {'command': subprocess.list2cmdline(command), 'url': url,
                  'health': health, 'duration_s': round(time.monotonic() - started, 2),
                  'output_tail': output[-10:]}
        return _result('demo_health', response.status == 200 and health.get('ok') is True, detail)
    except Exception as error:  # noqa: BLE001 - report any failure as a gate result
        return _result('demo_health', False, {
            'command': subprocess.list2cmdline(command), 'url': url,
            'error': f'{type(error).__name__}: {error}',
            'output_tail': output[-20:],
            'duration_s': round(time.monotonic() - started, 2)})
    finally:
        _stop_tree(proc)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', type=Path, default=PROJECT / 'pre-release-report.json',
                        help='报告写入位置（默认项目根 pre-release-report.json）')
    parser.add_argument('--skip-pytest', action='store_true')
    parser.add_argument('--skip-build', action='store_true')
    parser.add_argument('--exe', type=Path, help='直接复用已构建的 EXE（隐含 --skip-build）')
    parser.add_argument('--skip-demo', action='store_true')
    parser.add_argument('--pytest-args', default='', help='传给 pytest 的额外参数（字符串）')
    args = parser.parse_args(argv)

    version = project_version()
    started = time.monotonic()
    checks: list[dict] = []
    if not args.skip_pytest:
        checks.append(run_pytest(args.pytest_args.split()))
        if not checks[-1]['ok']:
            return _finish(args.out, version, checks, started)

    exe = args.exe
    if exe is None and not args.skip_build:
        built, result = build_exe()
        checks.append(result)
        if not result['ok']:
            return _finish(args.out, version, checks, started)
        exe = built
    if exe is None:
        exe = expected_exe(version)
    if not exe.is_file():
        checks.append(_result('build', False, {'error': f'EXE 不存在：{exe}'}))
        return _finish(args.out, version, checks, started)

    checks.append(check_diagnose(exe, version))
    if not checks[-1]['ok']:
        return _finish(args.out, version, checks, started)
    if not args.skip_demo:
        checks.append(check_demo_health(exe))
    return _finish(args.out, version, checks, started)


def _finish(out: Path, version: str, checks: list[dict], started: float) -> int:
    passed = all(item['ok'] for item in checks) and bool(checks)
    report = {
        'format': 'chat-journal-pre-release-v1',
        'version': version,
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'duration_s': round(time.monotonic() - started, 2),
        'passed': passed,
        'checks': checks,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                   encoding='utf-8')
    for item in checks:
        print(('✓' if item['ok'] else '✗') + f" {item['name']}", flush=True)
        for problem in item.get('problems') or []:
            print(f'    - {problem}', flush=True)
        if not item['ok'] and item.get('error'):
            print(f"    - {item['error']}", flush=True)
    print(('闸门通过' if passed else '闸门未通过') + f'；报告：{out}', flush=True)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
