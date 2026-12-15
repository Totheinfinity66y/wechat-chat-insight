"""Build a redacted diagnostics bundle for support requests.

The bundle answers "which paths were checked and why did each fail" without
ever containing database keys, message bodies or contact names.  Paths under
the user's home directory are rewritten to ``%USERPROFILE%`` and long hex
strings are masked as an extra safety net.
"""
from __future__ import annotations

import json
import os
import platform
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

_HEX = re.compile(r'(?<![0-9a-fA-F])([0-9a-fA-F]{64,})(?![0-9a-fA-F])')
_MASK = '<已隐藏>'


def redact_text(text: str, home: Path | str | None = None) -> str:
    """Remove the home directory and key-like hex strings from any text."""
    homes = []
    if home is not None:
        homes.append(str(home))
    for value in (Path.home(), os.environ.get('USERPROFILE'), os.environ.get('HOME')):
        if value:
            homes.append(str(value))
    for item in sorted(set(homes), key=len, reverse=True):
        if not item:
            continue
        variants = {item, item.replace('\\', '/'), item.replace('/', '\\')}
        for variant in variants:
            text = re.sub(re.escape(variant), '%USERPROFILE%', text, flags=re.IGNORECASE)
    return _HEX.sub(_MASK, text)


def redact_path(path: str | os.PathLike, home: Path | str | None = None) -> str:
    text = str(path)
    homes = [str(home)] if home is not None else []
    for value in (Path.home(), os.environ.get('USERPROFILE'), os.environ.get('HOME')):
        if value:
            homes.append(str(value))
    for item in sorted(set(homes), key=len, reverse=True):
        if text.lower().startswith(item.lower()):
            suffix = text[len(item):].replace('/', '\\')
            return '%USERPROFILE%' + suffix
    return text.replace('/', '\\')


def _read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _db_inventory(db_dir: Path, limit: int = 200) -> list[dict]:
    """File names and sizes only -- never page contents, salts or keys."""
    items: list[dict] = []
    try:
        paths = sorted(Path(db_dir).rglob('*.db'))
    except OSError:
        return items
    for path in paths[:limit]:
        try:
            stat = path.stat()
        except OSError:
            continue
        try:
            relative = str(path.relative_to(db_dir)).replace('/', '\\')
        except ValueError:
            relative = path.name
        items.append({'file': relative, 'size_mb': round(stat.st_size / 1048576, 2)})
    return items


def profile_diagnostics(home: Path | str | None = None, extra_profile: Path | None = None) -> list[dict]:
    """Inspect the WeChat key profile(s) without exposing key material."""
    home_path = Path(home) if home is not None else Path.home()
    candidates = [home_path / '.wechat-cli', home_path / 'wechat-cli']
    env = os.environ.get('WECHAT_INSIGHT_PROFILE')
    if env:
        candidates.insert(0, Path(env).expanduser())
    if extra_profile is not None:
        candidates.insert(0, Path(extra_profile).expanduser())
    seen: set[str] = set()
    items: list[dict] = []
    for profile in candidates:
        try:
            key = str(profile.resolve()).casefold()
        except OSError:
            key = str(profile).casefold()
        if key in seen:
            continue
        seen.add(key)
        if not profile.exists():
            continue
        config = _read_json(profile / 'config.json')
        keys = _read_json(profile / 'all_keys.json')
        db_dir = None
        if config and isinstance(config.get('db_dir'), str):
            db_dir = Path(os.path.expandvars(config['db_dir'])).expanduser()
        entry = {
            'path': redact_path(profile, home_path),
            'config': 'config.json' in {item.name for item in _files(profile)},
            'keys_file': keys is not None,
            'key_entries': len(keys) if keys is not None else 0,
            'key_files': sorted(keys) if keys is not None else [],
            'db_dir': redact_path(db_dir, home_path) if db_dir else None,
            'db_dir_exists': bool(db_dir and db_dir.is_dir()),
        }
        if db_dir and db_dir.is_dir():
            entry['databases'] = _db_inventory(db_dir, limit=40)
        items.append(entry)
    return items


def _files(path: Path) -> list[Path]:
    try:
        return sorted(item for item in path.iterdir() if item.is_file())
    except OSError:
        return []


def qq_key_diagnostics(home: Path | str | None = None) -> list[dict]:
    """Which QQ key files exist -- presence and size only, never the key text."""
    home_path = Path(home) if home is not None else Path.home()
    candidates = [home_path / '.qq-insight' / 'key.txt', home_path / 'qq-work' / 'qq_key.txt']
    env = os.environ.get('QQ_INSIGHT_KEY_FILE')
    if env:
        candidates.insert(0, Path(env).expanduser())
    items = []
    for path in candidates:
        if path.is_file():
            try:
                size = path.stat().st_size
            except OSError:
                size = None
            items.append({'path': redact_path(path, home_path), 'exists': True, 'bytes': size})
    return items


def _runtime(app_version: str | None) -> dict:
    from . import __version__
    return {
        'python': sys.version.split()[0],
        'executable': redact_text(sys.executable or ''),
        'platform': platform.platform(),
        'machine': platform.machine(),
        'frozen': bool(getattr(sys, 'frozen', False)),
        'version': app_version or __version__,
    }


def collect_diagnostics(home: Path | str | None = None, profile: Path | None = None,
                        include_processes: bool = True) -> dict:
    """Assemble the full redacted bundle used by the API and the CLI."""
    from . import __version__, discovery, log
    home_path = Path(home) if home is not None else Path.home()
    reports = discovery.discover(home=home_path if home is not None else None,
                                 include_processes=include_processes)
    payload = {
        'format': 'chat-journal-diagnostics-v1',
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'app': {'name': 'Chat Journal', 'version': __version__},
        'runtime': _runtime(None),
        'home': redact_path(home_path, home_path),
        'log': {
            'path': redact_path(log.log_path(), home_path),
            'lines': [redact_text(line, home_path) for line in log.tail()],
        },
        'discovery': {kind: report.to_dict() for kind, report in reports.items()},
        'profiles': profile_diagnostics(home_path, extra_profile=profile),
        'qq_keys': qq_key_diagnostics(home_path),
        'privacy': {
            'contains': ['路径', '文件名', '大小', '计数', '进程名与 PID', '最后 100 行日志'],
            'excludes': ['数据库密钥', '消息正文', '联系人姓名', '密钥文件内容'],
        },
        'notes': [
            '本文件可安全发送给开发者：家目录已替换为 %USERPROFILE%，长十六进制串已隐藏。',
            '如果仍然担心隐私，请只发送 discovery 段落。',
        ],
        'app_version_for_checks': __version__,
    }
    # Final safety net over the serialised form: no home path, no >=64-char hex.
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    text = redact_text(text, home_path)
    return json.loads(text)


def write_bundle(path: str | os.PathLike | None = None, **kwargs) -> Path:
    """Write the redacted bundle as UTF-8 JSON and return the file path."""
    payload = collect_diagnostics(**kwargs)
    target = Path(path).expanduser() if path else Path.cwd() / (
        'chat-journal-diagnostics-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.json')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    return target


def bundle_name() -> str:
    return 'chat-journal-diagnostics-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.json'


def summary_lines(payload: dict) -> list[str]:
    """Short console summary for ``wechat-insight diagnose``."""
    lines = [f"Chat Journal {payload.get('app', {}).get('version', '?')} 诊断"]
    for kind, report in (payload.get('discovery') or {}).items():
        best = report.get('best') or {}
        state = '可用' if best else '未找到'
        count = len(report.get('candidates') or [])
        lines.append(f'{kind}: {state}（候选 {count} 个'
                     + (f'，最佳 {best.get("path")}' if best else '') + '）')
    return lines
