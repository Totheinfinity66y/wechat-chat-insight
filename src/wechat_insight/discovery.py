"""Evidence-based discovery of local WeChat and QQ data directories.

The old code guessed one default path per layout.  This module collects *all*
plausible hints -- an explicit path, vendor ``.ini`` files, Windows Known
Folders, OneDrive roots, the default layout and a bounded shallow scan -- probes
each of them (existence, readability, layout, account and database counts) and
returns a ranked list instead of a single guess.

Everything here is read-only and time-bounded: no recursive traversal beyond
two directory levels, no file contents are decrypted, and OneDrive online
placeholders are never opened (only names and sizes are inspected).
"""
from __future__ import annotations

import configparser
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

CONFIDENCE = {
    'explicit': 100,
    'vendor-config': 90,
    'known-folder': 80,
    'onedrive': 70,
    'default': 60,
    'scan': 40,
    'store': 35,
}

_DATA_SUFFIXES = ('xwechat_files', 'wechat files', 'tencent files')
_DB_LIMIT = 400
_TOTAL_BUDGET = 2.5  # seconds for a full discovery pass
_MAX_CHECKED = 200


# --------------------------------------------------------------- utilities ---

def read_config_text(path: str | os.PathLike) -> str | None:
    """Read a vendor config file without ever failing on encoding.

    ``utf-8-sig`` (BOM) first, then ``gb18030`` (Chinese Windows ANSI), and a
    lossy UTF-8 fallback for genuinely broken files.  Environment variables are
    expanded so ``%USERPROFILE%\\Documents`` works as written by the vendor.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    text: str | None = None
    for encoding in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode('utf-8', errors='replace')
    return os.path.expandvars(text)


def parse_ini_values(text: str) -> dict[str, str]:
    """Best-effort ``key=value`` extraction from a vendor ini.

    Vendor files are not always well-formed: some have no section header, some
    use duplicate keys.  Parsing problems must never abort discovery, so fall
    back to a line-by-line scan.
    """
    values: dict[str, str] = {}
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(text)
        for section in parser.sections():
            for key, value in parser.items(section):
                values[key.strip().lower()] = value.strip()
        return values
    except (configparser.Error, ValueError):
        pass
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(('#', ';', '[')):
            continue
        if '=' in line:
            key, value = line.split('=', 1)
            values[key.strip().lower()] = value.strip()
    return values


def _clean(text: str | None) -> str | None:
    if not text:
        return None
    value = text.strip().strip('"').strip("'").rstrip(',')
    return value or None


def _as_path(text: str | None, home: Path | None = None) -> Path | None:
    value = _clean(text)
    if not value:
        return None
    value = os.path.expandvars(value)
    if value.startswith('~'):
        value = os.path.expanduser(value)
    path = Path(value)
    return path


def _dedupe(items: list[tuple[Path, str, int]]) -> list[tuple[Path, str, int]]:
    seen: set[str] = set()
    result: list[tuple[Path, str, int]] = []
    for path, source, confidence in items:
        try:
            key = str(path.resolve()).casefold()
        except OSError:
            key = str(path).casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append((path, source, confidence))
    return result


def _dirs(path: Path) -> list[Path]:
    """One level of real directories; unreadable paths yield an empty list."""
    try:
        entries = list(os.scandir(path))
    except OSError:
        return []
    return [Path(entry.path) for entry in entries
            if entry.is_dir(follow_symlinks=False) and not entry.name.startswith('.')]


def _file_count(path: Path, pattern: str = '*.db', limit: int = _DB_LIMIT) -> int:
    count = 0
    try:
        for entry in os.scandir(path):
            if entry.name.lower().endswith(pattern.lstrip('*')) and entry.is_file(follow_symlinks=False):
                count += 1
                if count >= limit:
                    return count
    except OSError:
        pass
    return count


def _newest_mtime(paths: list[Path]) -> float:
    newest = 0.0
    for path in paths:
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    return newest


def _iso(mtime: float) -> str | None:
    if not mtime:
        return None
    return datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(timespec='seconds')


# ---------------------------------------------------------------- records ----

@dataclass
class Candidate:
    """One probed place that may hold WeChat or QQ data."""

    source: str
    path: Path
    layout: str = 'unknown'      # wechat4 | wechat3 | qq | unknown
    confidence: int = 0
    exists: bool = False
    readable: bool = False
    accounts: int = 0
    db_count: int = 0
    latest_mtime: float = 0.0
    evidence: str = ''
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.exists and self.readable and self.layout != 'unknown' and self.db_count > 0

    def sort_key(self):
        return (-self.confidence, -self.latest_mtime, -self.db_count,
                -self.accounts, str(self.path).casefold())

    def to_dict(self, redact: bool = True) -> dict:
        return {
            'source': self.source,
            'path': redact_path(self.path) if redact else str(self.path),
            'layout': self.layout,
            'confidence': self.confidence,
            'exists': self.exists,
            'readable': self.readable,
            'accounts': self.accounts,
            'db_count': self.db_count,
            'latest_mtime': _iso(self.latest_mtime),
            'evidence': self.evidence,
            'error': self.error,
            'notes': list(self.notes),
        }


@dataclass
class Hint:
    path: Path
    layout: str
    source: str = 'vendor-config'
    evidence: str = ''


@dataclass
class DiscoveryReport:
    kind: str
    candidates: list[Candidate] = field(default_factory=list)
    checked: list[dict] = field(default_factory=list)
    processes: list[dict] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    elapsed_ms: int = 0

    def add(self, candidate: Candidate) -> Candidate:
        candidate.confidence = max(candidate.confidence, CONFIDENCE.get(candidate.source, 0))
        for existing in self.candidates:
            if existing.layout != candidate.layout:
                continue
            try:
                same = str(existing.path.resolve()).casefold() == str(candidate.path.resolve()).casefold()
            except OSError:
                same = str(existing.path).casefold() == str(candidate.path).casefold()
            if not same:
                continue
            # Keep the strongest evidence for the same physical directory.
            if candidate.confidence > existing.confidence:
                existing.confidence = candidate.confidence
                existing.evidence = candidate.evidence or existing.evidence
                existing.source = candidate.source
            existing.db_count = max(existing.db_count, candidate.db_count)
            existing.accounts = max(existing.accounts, candidate.accounts)
            existing.latest_mtime = max(existing.latest_mtime, candidate.latest_mtime)
            existing.readable = existing.readable or candidate.readable
            for note in candidate.notes:
                if note not in existing.notes:
                    existing.notes.append(note)
            return existing
        self.candidates.append(candidate)
        reason = candidate.evidence or candidate.error or (
            f'{candidate.accounts} 个账号 / {candidate.db_count} 个数据库'
            if candidate.usable else '没有识别到数据库')
        self.mark(candidate.path, candidate.source, candidate.usable, reason)
        return candidate

    def mark(self, path: Path, source: str, ok: bool, reason: str) -> None:
        if len(self.checked) >= _MAX_CHECKED:
            return
        self.checked.append({'path': redact_path(path), 'source': source,
                             'ok': bool(ok), 'reason': reason})

    def ranked(self, layouts: tuple[str, ...] | None = None) -> list[Candidate]:
        items = [c for c in self.candidates
                 if layouts is None or c.layout in layouts]
        return sorted(items, key=lambda item: item.sort_key())

    def best(self, layouts: tuple[str, ...] = ('wechat4',)) -> Candidate | None:
        for candidate in self.ranked(layouts):
            if candidate.usable:
                return candidate
        return None

    def summary(self, limit: int = 4) -> str:
        """Short, human-readable 'what was checked and why it failed' text."""
        failures = [item for item in self.checked if not item['ok']]
        if not failures:
            return ''
        shown = '；'.join(f"{item['path']}（{item['reason']}）" for item in failures[:limit])
        more = len(failures) - limit
        return shown + (f' 等 {len(failures)} 处' if more > 0 else '')

    def primary_layout(self) -> tuple[str, ...]:
        return ('qq',) if self.kind == 'qq' else ('wechat4',)

    def to_dict(self, redact: bool = True) -> dict:
        primary = self.primary_layout()
        best = self.best(primary)
        return {
            'kind': self.kind,
            'elapsed_ms': self.elapsed_ms,
            'candidates': [item.to_dict(redact) for item in self.ranked()],
            'best': best.to_dict(redact) if best is not None else None,
            'checked': list(self.checked),
            'processes': list(self.processes),
            'hints': list(self.hints),
            'errors': list(self.errors),
        }


def redact_path(path: str | os.PathLike) -> str:
    """Replace the user's home directory with ``%USERPROFILE%``."""
    text = str(path)
    homes = []
    for value in (Path.home(), os.environ.get('USERPROFILE'), os.environ.get('HOME')):
        if value:
            homes.append(str(value))
    for home in sorted(set(homes), key=len, reverse=True):
        if text.lower().startswith(home.lower()):
            return '%USERPROFILE%' + text[len(home):].replace('/', '\\')
    return text.replace('/', '\\')


# ------------------------------------------------------------ known folders --

def known_documents_dir() -> Path | None:
    """Windows Documents Known Folder (honours OneDrive / localization)."""
    from .config import _documents_dir
    return _documents_dir()


def shell_personal_dir() -> Path | None:
    """Fallback via ``User Shell Folders\\Personal`` (survives shell API issues)."""
    if os.name != 'nt':
        return None
    try:
        import winreg
    except ImportError:
        return None
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders')
        with key:
            value, _kind = winreg.QueryValueEx(key, 'Personal')
        text = os.path.expandvars(str(value))
        path = Path(text)
        return path if path.is_dir() else None
    except OSError:
        return None


def documents_roots(home: Path | None = None) -> list[tuple[Path, str, int]]:
    """Candidate Documents folders (and their OneDrive roots), with provenance.

    When a ``home`` is passed the list is hermetic (``home/Documents`` and
    ``home`` only); production callers pass ``None`` to get Known Folder,
    User Shell Folders, every OneDrive root and ``home/Documents``.
    """
    home_path = Path(home) if home is not None else Path.home()
    if home is not None:
        return _dedupe([(home_path / 'Documents', 'default', CONFIDENCE['default']),
                        (home_path, 'default', CONFIDENCE['default'])])
    roots: list[tuple[Path, str, int]] = []
    known = known_documents_dir()
    if known is not None:
        roots.append((known, 'known-folder', CONFIDENCE['known-folder']))
    personal = shell_personal_dir()
    if personal is not None:
        roots.append((personal, 'known-folder', CONFIDENCE['known-folder']))
    for variable in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        base = os.environ.get(variable)
        if not base:
            continue
        root = Path(base).expanduser()
        roots.append((root, 'onedrive', CONFIDENCE['onedrive']))
        roots.append((root / 'Documents', 'onedrive', CONFIDENCE['onedrive']))
    roots.append((home_path / 'Documents', 'default', CONFIDENCE['default']))
    roots.append((home_path, 'default', CONFIDENCE['default']))
    return _dedupe(roots)


def child_scan(root: str | os.PathLike, suffixes: tuple[str, ...] = _DATA_SUFFIXES,
               depth: int = 1, deadline: float | None = None) -> list[Path]:
    """Bounded shallow scan for folders whose name ends with a suffix.

    Backslashes in *suffixes* are normalised so ``tencent\\files`` matches
    ``Tencent Files`` -- this is what makes localized ``文档`` folders work
    without hard-coding any language.
    """
    matches: list[Path] = []
    root_path = Path(root)
    if not root_path.is_dir():
        return matches
    normalised = tuple(_name_key(item) for item in suffixes)
    queue: list[tuple[Path, int]] = [(root_path, 1)]
    while queue:
        current, level = queue.pop(0)
        if deadline is not None and time.monotonic() > deadline:
            break
        for child in _dirs(current):
            name = _name_key(child.name)
            if any(name.endswith(item) for item in normalised):
                matches.append(child)
            elif level < depth:
                queue.append((child, level + 1))
    return matches


def _name_key(name: str) -> str:
    """Case- and separator-insensitive folder name used for suffix matching."""
    return name.replace('_', ' ').replace('-', ' ').replace('\\', ' ').strip().casefold()


def _level_of(root: Path, match: Path) -> int:
    try:
        return len(match.relative_to(root).parts)
    except ValueError:
        return 1


# --------------------------------------------------------------- vendor ini --

def _my_document_keys(values: dict[str, str]) -> list[str]:
    keys = []
    for key in values:
        lowered = key.replace('_', '').replace(' ', '')
        if ('mydocument' in lowered or 'documents' in lowered
                or 'filesavepath' in lowered or 'file save' in key):
            keys.append(key)
    return keys


def vendor_hints(home: Path | None = None) -> list[Hint]:
    """Read WeChat's own config files for the real save path.

    WeChat 4.x stores ``MyDocument`` (the *parent* folder) in
    ``%APPDATA%\\Tencent\\xwechat\\config\\*.ini``; 3.x uses
    ``%APPDATA%\\Tencent\\WeChat\\All Users\\config\\*.ini``.  Parsing failures
    simply produce no hint.
    """
    hints: list[Hint] = []
    appdata = os.environ.get('APPDATA')
    if not appdata:
        return hints
    config_dirs = (
        (Path(appdata) / 'Tencent' / 'xwechat' / 'config', 'wechat4'),
        (Path(appdata) / 'Tencent' / 'WeChat' / 'All Users' / 'config', 'wechat3'),
    )
    for directory, kind in config_dirs:
        if not directory.is_dir():
            continue
        files = sorted(path for path in _dirs_files(directory) if path.suffix.lower() == '.ini')
        for ini in files:
            text = read_config_text(ini)
            if not text:
                continue
            values = parse_ini_values(text)
            for key in _my_document_keys(values):
                value = _clean(values.get(key))
                if not value:
                    continue
                base = _as_path(value, home)
                if base is None:
                    continue
                if kind == 'wechat4':
                    if base.name.casefold() == 'xwechat_files':
                        hints.append(Hint(base, 'wechat4', evidence=f'{ini.name}: {key}={value}'))
                    else:
                        # Vendor stores the parent Documents folder, not xwechat_files.
                        hints.append(Hint(base / 'xwechat_files', 'wechat4',
                                          evidence=f'{ini.name}: {key}={value}（父目录）'))
                else:
                    target = base if base.is_dir() else base.parent
                    hints.append(Hint(target, 'wechat3', evidence=f'{ini.name}: {key}={value}'))
    return hints


def _dirs_files(path: Path) -> list[Path]:
    try:
        entries = list(os.scandir(path))
    except OSError:
        return []
    return [Path(entry.path) for entry in entries
            if entry.is_file(follow_symlinks=False)]


# ------------------------------------------------------------------ probes --

def _is_storage(path: Path) -> bool:
    if not path.is_dir():
        return False
    if (path / 'message').is_dir() or (path / 'contact').is_dir():
        return True
    return _file_count(path) > 0


def _storage_paths(root: Path) -> list[Path]:
    """Resolve ``root`` (db_storage / account dir / xwechat_files root)."""
    name = root.name.casefold()
    if name == 'db_storage':
        return [root] if _is_storage(root) else []
    if root.is_dir() and (root / 'db_storage').is_dir():
        storage = root / 'db_storage'
        return [storage] if _is_storage(storage) else []
    found: list[Path] = []
    for child in _dirs(root):
        storage = child / 'db_storage'
        if storage.is_dir() and _is_storage(storage):
            found.append(storage)
    return found


def _candidate(source: str, path: Path, layout: str, evidence: str,
               accounts: int, db_count: int, latest: float,
               notes: list[str] | None = None) -> Candidate:
    try:
        readable = os.access(path, os.R_OK)
    except OSError:
        readable = False
    return Candidate(source=source, path=path, layout=layout,
                     confidence=CONFIDENCE.get(source, 0), exists=True,
                     readable=readable, accounts=accounts, db_count=db_count,
                     latest_mtime=latest, evidence=evidence, notes=notes or [])


def probe_wechat(path: str | os.PathLike, source: str, evidence: str,
                 confidence: int | None = None) -> list[Candidate]:
    """Probe an explicit path / root for WeChat 4.x databases."""
    root = Path(path)
    if not root.exists():
        return []
    candidates: list[Candidate] = []
    for storage in _storage_paths(root):
        dbs = sorted(storage.glob('*.db'))[:_DB_LIMIT]
        count = _file_count(storage)
        if not count:
            # Message shards may live in subfolders; count them too.
            for sub in _dirs(storage):
                count += _file_count(sub)
        candidates.append(_candidate(
            source, storage, 'wechat4', evidence,
            accounts=1, db_count=count, latest=_newest_mtime(dbs)))
    return candidates


def probe_wechat3(path: str | os.PathLike, source: str, evidence: str) -> list[Candidate]:
    """Probe ``WeChat Files/<wxid>`` (or its parent) for the 3.x layout."""
    root = Path(path)
    if not root.is_dir():
        return []
    account_dirs = [root] if (root / 'Msg').is_dir() else [
        child for child in _dirs(root) if (child / 'Msg').is_dir()]
    candidates: list[Candidate] = []
    for account in account_dirs:
        try:
            msg_dbs = sorted((account / 'Msg').rglob('*.db'))[:_DB_LIMIT]
        except OSError:
            continue
        if not msg_dbs:
            continue
        candidates.append(_candidate(
            source, account, 'wechat3', evidence, accounts=1,
            db_count=len(msg_dbs), latest=_newest_mtime(msg_dbs),
            notes=['微信 3.x 布局：仅能识别，当前只支持 4.x 自动解密']))
    return candidates


def probe_qq(path: str | os.PathLike, source: str, evidence: str) -> list[Candidate]:
    """Probe a ``Tencent Files`` root for ``<uin>/nt_qq/nt_db/nt_msg.db``."""
    root = Path(path)
    if not root.is_dir():
        return []
    accounts: list[tuple[Path, Path]] = []
    # A single account folder was passed directly.
    if (root / 'nt_qq' / 'nt_db' / 'nt_msg.db').is_file():
        accounts.append((root.name, root / 'nt_qq' / 'nt_db'))
    for child in _dirs(root):
        if not child.name.isdigit():
            continue
        db_dir = child / 'nt_qq' / 'nt_db'
        if (db_dir / 'nt_msg.db').is_file():
            accounts.append((child.name, db_dir))
    if not accounts:
        return []
    newest = _newest_mtime([db / 'nt_msg.db' for _uin, db in accounts])
    return [_candidate(source, root, 'qq', evidence, accounts=len(accounts),
                       db_count=len(accounts), latest=newest)]


# ---------------------------------------------------------------- discovery --

def discover_wechat(explicit: str | os.PathLike | None = None, home: Path | None = None,
                   include_processes: bool = False) -> DiscoveryReport:
    """Collect and rank every WeChat data-location candidate."""
    started = time.monotonic()
    deadline = started + _TOTAL_BUDGET
    report = DiscoveryReport(kind='wechat')

    if explicit:
        root = Path(explicit).expanduser()
        for candidate in probe_wechat(root, 'explicit', '用户指定'):
            report.add(candidate)
        for candidate in probe_wechat3(root, 'explicit', '用户指定'):
            report.add(candidate)
            report.hints.append('检测到微信 3.x 数据；当前仅支持 4.x 自动解密')
        if not report.candidates:
            report.mark(root, 'explicit', False,
                        '不存在或不是微信数据目录（需 db_storage 或含 db_storage 的账号目录）')
        report.elapsed_ms = int((time.monotonic() - started) * 1000)
        if include_processes:
            report.processes = _wechat_processes()
        return report

    # 1. Vendor configuration is the strongest evidence after an explicit path.
    for hint in vendor_hints(home):
        if time.monotonic() > deadline:
            report.errors.append('已到达发现时间预算，部分候选未检查')
            break
        path = hint.path
        existing = path.exists()
        if not existing:
            report.mark(path, hint.source, False, f'{hint.evidence}：路径不存在')
            report.hints.append(f'{hint.evidence} 指向的目录不存在，已继续查找')
            continue
        if hint.layout == 'wechat4':
            found = probe_wechat(path, hint.source, hint.evidence)
        else:
            found = probe_wechat3(path, hint.source, hint.evidence)
        if not found:
            report.mark(path, hint.source, False, f'{hint.evidence}：不是有效的微信布局')
        for candidate in found:
            report.add(candidate)
        if hint.layout == 'wechat3' and found:
            report.hints.append('检测到微信 3.x 数据；当前仅支持 4.x 自动解密，可手动指定或升级微信')

    # 2. Known Folder / OneDrive / default Documents, plus a bounded shallow scan
    #    for localised folder names (文档, Dokumente, ...).
    for root, source, confidence in documents_roots(home):
        if time.monotonic() > deadline:
            report.errors.append('已到达发现时间预算，部分目录未检查')
            break
        if not root.exists():
            report.mark(root, source, False, '目录不存在')
            continue
        matches = child_scan(root, _DATA_SUFFIXES, depth=2, deadline=deadline)
        if not matches:
            report.mark(root, source, False, '没有 xwechat_files / WeChat Files / Tencent Files')
            continue
        for match in matches:
            level = _level_of(root, match)
            name = _name_key(match.name)
            if name.endswith('xwechat files'):
                found = probe_wechat(match, source if level == 1 else 'scan',
                                     f'在 {redact_path(root)} 下发现')
                if level > 1:
                    report.hints.append(f'本地化目录：{redact_path(match)} 位于 {redact_path(root)} 下层')
            elif name.endswith('wechat files'):
                found = probe_wechat3(match, source if level == 1 else 'scan',
                                      f'在 {redact_path(root)} 下发现')
                if found:
                    report.hints.append('检测到微信 3.x 数据；当前仅支持 4.x 自动解密，可手动指定或升级微信')
            else:
                continue
            if not found:
                report.mark(match, source, False, '目录存在但没有有效数据库')
            for candidate in found:
                if level > 1 and candidate.source == 'scan':
                    candidate.confidence = CONFIDENCE['onedrive'] if source == 'onedrive' else CONFIDENCE['scan']
                report.add(candidate)

    # 3. Microsoft Store (MSIX) layout -- research inference, low confidence.
    for store_path in _store_wechat_dirs():
        if not store_path.exists():
            report.mark(store_path, 'store', False, 'Store 数据目录不存在')
            continue
        found = probe_wechat(store_path, 'store', 'Microsoft Store 版本推断路径')
        if not found:
            report.mark(store_path, 'store', False, 'Store 目录存在但没有 db_storage')
        for candidate in found:
            report.add(candidate)

    if not report.candidates:
        report.errors.append('没有找到任何微信数据候选')
    report.elapsed_ms = int((time.monotonic() - started) * 1000)
    if include_processes:
        report.processes = _wechat_processes()
    return report


def _store_wechat_dirs() -> list[Path]:
    local = os.environ.get('LOCALAPPDATA')
    if not local:
        return []
    packages = Path(local) / 'Packages'
    fixed = packages / 'TencentWeChatLimited.forWindows10_sdtnhv12zgd7a' / 'LocalCache' / 'Roaming' / 'Tencent' / 'WeChatAppStore' / 'WeChatAppStore Files'
    roots = [fixed]
    try:
        for entry in os.scandir(packages):
            if entry.name.lower().startswith('tencentwechatlimited') and entry.is_dir():
                guess = Path(entry.path) / 'LocalCache' / 'Roaming' / 'Tencent' / 'WeChatAppStore' / 'WeChatAppStore Files'
                if guess != fixed:
                    roots.append(guess)
    except OSError:
        pass
    return roots


def discover_qq(explicit: str | os.PathLike | None = None, home: Path | None = None,
                include_processes: bool = False) -> DiscoveryReport:
    """Collect and rank every QQ NT data-root candidate."""
    started = time.monotonic()
    deadline = started + _TOTAL_BUDGET
    report = DiscoveryReport(kind='qq')

    if explicit:
        root = Path(explicit).expanduser()
        found = probe_qq(root, 'explicit', '用户指定')
        if found:
            for candidate in found:
                report.add(candidate)
        else:
            report.mark(root, 'explicit', False, '没有 <QQ号>/nt_qq/nt_db/nt_msg.db')
        report.elapsed_ms = int((time.monotonic() - started) * 1000)
        if include_processes:
            report.processes = _qq_processes()
        return report

    # 1. UserDataInfo.ini (already decoded with the BOM/GB18030 fallback chain).
    ini_root = None
    ini_error = None
    try:
        from . import qq_source
        ini_root = qq_source._windows_root()
        ini_error = qq_source.ini_error()
    except Exception as error:  # never fatal: vendor parsing is optional evidence
        ini_error = str(error)
    if ini_root is not None:
        if ini_root.is_dir():
            found = probe_qq(ini_root, 'vendor-config',
                             f'UserDataInfo.ini → {redact_path(ini_root)}')
            if found:
                for candidate in found:
                    report.add(candidate)
            else:
                report.mark(ini_root, 'vendor-config', False,
                            'UserDataInfo.ini 指向的目录没有 QQ NT 数据库')
        else:
            report.mark(ini_root, 'vendor-config', False, 'UserDataInfo.ini 指向的目录已不存在')
            report.hints.append(
                f'UserDataInfo.ini 指向 {redact_path(ini_root)}（不存在），已改为查找真实文档目录')
    elif ini_error:
        report.errors.append(ini_error)

    # 2. Known Folder / OneDrive / default Documents + localised scan.
    for root, source, confidence in documents_roots(home):
        if time.monotonic() > deadline:
            report.errors.append('已到达发现时间预算，部分目录未检查')
            break
        if not root.exists():
            report.mark(root, source, False, '目录不存在')
            continue
        matches = child_scan(root, ('tencent files',), depth=2, deadline=deadline)
        if not matches:
            report.mark(root, source, False, '没有 Tencent Files')
            continue
        for match in matches:
            level = _level_of(root, match)
            found = probe_qq(match, source if level == 1 else 'scan',
                             f'在 {redact_path(root)} 下发现')
            if not found:
                report.mark(match, source, False, '目录存在但没有 nt_msg.db')
                continue
            for candidate in found:
                if level > 1 and candidate.source == 'scan':
                    candidate.confidence = CONFIDENCE['onedrive'] if source == 'onedrive' else CONFIDENCE['scan']
                report.add(candidate)
            if level > 1:
                report.hints.append(f'本地化目录：{redact_path(match)}（QQ）')

    if not report.candidates:
        report.errors.append('没有找到任何 QQ 数据候选')
    report.elapsed_ms = int((time.monotonic() - started) * 1000)
    if include_processes:
        report.processes = _qq_processes()
    return report


def _wechat_processes() -> list[dict]:
    if os.name != 'nt':
        return []
    try:
        from . import wechat_key
        snapshot = wechat_key.process_snapshot()
    except Exception:
        return []
    return [{'name': item['name'], 'pid': item['pid'], 'memory_mb': item.get('memory_mb')}
            for item in snapshot]


def _qq_processes() -> list[dict]:
    if os.name != 'nt':
        return []
    try:
        from . import qq_key
        return [{'name': 'QQ.exe', 'pid': pid} for pid in qq_key.qq_pids()]
    except Exception:
        return []


def discover(home: Path | None = None, include_processes: bool = False) -> dict:
    """Both reports, for diagnostics and setup."""
    wechat = discover_wechat(home=home, include_processes=include_processes)
    qq = discover_qq(home=home, include_processes=include_processes)
    return {'wechat': wechat, 'qq': qq}
