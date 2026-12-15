"""Location of the local WeChat data directory and its per-database keys."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

PROFILE_ENV = 'WECHAT_INSIGHT_PROFILE'


@dataclass(frozen=True)
class Profile:
    root: Path
    db_dir: Path
    keys: dict

    def key_for(self, relative: str) -> dict | None:
        return self.keys.get(relative.replace('/', '\\'))


def load_profile(root: str | os.PathLike | None = None) -> Profile:
    base = Path(root or os.environ.get(PROFILE_ENV) or Path.home() / '.wechat-cli').expanduser()
    config_path = base / 'config.json'
    keys_path = base / 'all_keys.json'
    if not config_path.is_file():
        raise FileNotFoundError(
            f'未找到配置文件 {config_path}。请先在本机提取微信数据库密钥，或用 --profile 指定目录。'
        )
    if not keys_path.is_file():
        raise FileNotFoundError(f'未找到密钥文件 {keys_path}。')
    config = json.loads(config_path.read_text(encoding='utf-8'))
    db_path = config.get('db_dir') if isinstance(config, dict) else None
    if not isinstance(db_path, str) or not db_path.strip():
        raise ValueError(f'配置文件未填写数据库目录：{config_path}')
    db_dir = Path(db_path).expanduser()
    if not db_dir.is_dir():
        raise FileNotFoundError(f'数据库目录不存在：{db_dir}')
    keys = json.loads(keys_path.read_text(encoding='utf-8'))
    if not isinstance(keys, dict):
        raise ValueError(f'密钥文件格式无效：{keys_path}')
    return Profile(root=base, db_dir=db_dir, keys=keys)


SEARCH_ROOTS = ('Desktop', 'Downloads', 'Documents', '.')


def _profile_ok(path: Path) -> bool:
    return (path / 'config.json').is_file() and (path / 'all_keys.json').is_file()


def _data_dir(path: Path) -> Path | None:
    """Return a db_storage folder if the path looks like WeChat 4.x data."""
    if path.name == 'db_storage' and path.is_dir():
        return path
    if (path / 'db_storage').is_dir():
        return path / 'db_storage'
    return None


def _documents_dir() -> Path | None:
    """Real Windows Documents folder, including OneDrive / localized redirection."""
    if os.name != 'nt':
        return None
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class _Guid(ctypes.Structure):
            _fields_ = [
                ('Data1', wintypes.DWORD),
                ('Data2', wintypes.WORD),
                ('Data3', wintypes.WORD),
                ('Data4', ctypes.c_ubyte * 8),
            ]

        guid = _Guid.from_buffer_copy(
            uuid.UUID('{FDD39AD0-238F-46AF-ADB4-6C85480369C7}').bytes_le
        )
        pointer = ctypes.c_void_p()
        result = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(guid), 0, None, ctypes.byref(pointer)
        )
        if result != 0 or not pointer.value:
            return None
        try:
            return Path(ctypes.wstring_at(pointer.value))
        finally:
            ctypes.windll.ole32.CoTaskMemFree(pointer)
    except Exception:
        return None


def is_wechat_data_dir(path: str | os.PathLike) -> bool:
    """Whether a path is a WeChat ``db_storage`` folder or its account parent."""
    target = Path(path).expanduser()
    if _data_dir(target) is not None:
        return True
    if not target.is_dir():
        return False
    if (target / 'message').is_dir() or (target / 'contact').is_dir():
        return True
    try:
        return any(target.glob('*.db'))
    except OSError:
        return False


def wechat_data_dirs(home: Path | None = None) -> list[Path]:
    """Ranked WeChat 4.x ``db_storage`` folders (multiple accounts included)."""
    from . import discovery
    report = discovery.discover_wechat(home=home)
    found: list[Path] = []
    seen: set[str] = set()
    for candidate in report.ranked(('wechat4',)):
        if not candidate.usable:
            continue
        try:
            key = str(candidate.path.resolve()).casefold()
        except OSError:
            key = str(candidate.path).casefold()
        if key not in seen:
            seen.add(key)
            found.append(candidate.path)
    return found


def wechat_data_report(explicit: str | os.PathLike | None = None,
                       home: Path | None = None):
    """Discovery report for WeChat (kept separate to avoid a circular import)."""
    from . import discovery
    return discovery.discover_wechat(explicit=explicit, home=home)


def normalize_wechat_data_dir(path: str | os.PathLike) -> list[Path]:
    """Resolve a manually supplied path to usable ``db_storage`` folders.

    Accepts ``db_storage`` itself, an account folder that contains it, or an
    ``xwechat_files`` root with several accounts.
    """
    from . import discovery
    candidates = discovery.probe_wechat(path, 'explicit', '手动指定')
    return [candidate.path for candidate in candidates if candidate.usable]


def _state(found: bool, data: Path | None, layout: str | None,
           key_error: str | None = None) -> str:
    if found:
        return 'ok'
    if layout == 'wechat3':
        return 'unsupported'
    if data is not None:
        return 'permission' if key_error and '权限' in key_error else 'no_key'
    return 'no_data'


def discover(explicit: str | os.PathLike | None = None) -> dict:
    """Find a usable profile or data directory without opening any database."""
    from . import discovery
    checked: list[dict] = []
    errors: list[str] = []
    key_candidates: list[dict] = []
    hints: list[str] = []

    def report(profile: Profile | None, data: Path | None = None, note: str = '',
               state: str | None = None, candidates: list[dict] | None = None,
               report_obj=None) -> dict:
        state_value = state or _state(profile is not None, data, None, errors[0] if errors else None)
        return {
            'found': profile is not None,
            'profile': str(profile.root.resolve()) if profile else None,
            'db_dir': str(profile.db_dir) if profile else None,
            'data_dir': str(data) if data else None,
            'checked': checked,
            'candidates': candidates or [],
            'key_candidates': key_candidates,
            'hints': hints,
            'state': state_value,
            'message': note or '没有找到密钥文件，请选择密钥目录。',
            'discovery': report_obj.to_dict() if report_obj is not None else None,
        }

    def usable(path: Path) -> Profile | None:
        try:
            return load_profile(path)
        except (OSError, ValueError) as error:
            errors.append(str(error))
            return None

    if explicit:
        path = Path(explicit).expanduser()
        checked.append({'path': str(path), 'source': 'explicit', 'ok': False,
                        'reason': '用户指定的密钥/数据目录'})
        if _profile_ok(path):
            profile = usable(path)
            if profile is not None:
                checked[-1]['ok'] = True
                return report(profile, note='已使用指定目录', state='ok')
            return report(None, state='no_key', note=errors[-1])
        data_report = wechat_data_report(explicit=path)
        candidates = [item.to_dict() for item in data_report.ranked()]
        hints.extend(data_report.hints)
        best = data_report.best(('wechat4',))
        if best is not None:
            checked[-1]['ok'] = True
            return report(None, best.path,
                          '指定目录是微信数据目录，请点击「提取微信密钥」。',
                          state='no_key', candidates=candidates, report_obj=data_report)
        three_x = data_report.best(('wechat3',))
        if three_x is not None:
            return report(None, three_x.path,
                          '检测到微信 3.x 数据；当前仅支持 4.x 自动解密，可手动指定 db_storage 或升级微信。',
                          state='unsupported', candidates=candidates, report_obj=data_report)
        return report(None, note='指定目录须同时包含 config.json 和 all_keys.json，'
                                '或填写微信 db_storage 数据目录。', state='no_data',
                     candidates=candidates, report_obj=data_report)

    home = Path.home()
    direct = [home / '.wechat-cli', home / 'wechat-cli']
    if env := os.environ.get(PROFILE_ENV):
        direct.insert(0, Path(env).expanduser())
    for path in direct:
        checked.append({'path': str(path), 'source': 'key-profile', 'ok': False,
                        'reason': '密钥目录'})
        key_candidates.append({'path': str(path), 'ok': False})
        if _profile_ok(path) and (profile := usable(path)):
            checked[-1]['ok'] = True
            key_candidates[-1]['ok'] = True
            return report(profile, note='已找到可用的密钥目录', state='ok')

    data_hits: list[Path] = []
    for root_name in SEARCH_ROOTS:
        root = (home / root_name).resolve()
        if not root.is_dir():
            continue
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or child.name.startswith('.'):
                continue
            checked.append({'path': str(child), 'source': 'key-search', 'ok': False,
                            'reason': '搜索密钥目录'})
            key_candidates.append({'path': str(child), 'ok': False})
            if _profile_ok(child) and (profile := usable(child)):
                checked[-1]['ok'] = True
                key_candidates[-1]['ok'] = True
                return report(profile, note='已找到可用的密钥目录', state='ok')
            for candidate in discovery.probe_wechat(child, 'scan', '搜索密钥目录时发现'):
                if candidate.usable and candidate.path not in data_hits:
                    data_hits.append(candidate.path)

    data_report = discovery.discover_wechat()
    for candidate in data_report.ranked(('wechat4',)):
        if candidate.usable and candidate.path not in data_hits:
            data_hits.append(candidate.path)
    hints.extend(data_report.hints)
    candidates = [item.to_dict() for item in data_report.ranked()]
    checked.extend(item for item in data_report.checked if item not in checked)

    if data_hits:
        # A broken key file must never hide the fact that data was found.
        message = '找到了微信数据目录，请点击「提取微信密钥」，或指定密钥目录。'
        return report(None, data_hits[0], message, state='no_key',
                      candidates=candidates, report_obj=data_report)
    three_x = data_report.best(('wechat3',))
    if three_x is not None:
        return report(None, three_x.path,
                      '检测到微信 3.x 数据；当前仅支持 4.x 自动解密，可手动指定 db_storage 或升级微信。',
                      state='unsupported', candidates=candidates, report_obj=data_report)
    if errors:
        return report(None, note=errors[0], state='no_key',
                      candidates=candidates, report_obj=data_report)
    detail = data_report.summary()
    note = '没有找到微信数据目录。'
    if detail:
        note += f'已检查：{detail}。'
    note += '请登录电脑版微信并同步消息后重试，或点「手动指定」。'
    return report(None, note=note, state='no_data', candidates=candidates,
                  report_obj=data_report)
