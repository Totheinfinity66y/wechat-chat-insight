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
    db_dir = Path(config.get('db_dir', '')).expanduser()
    if not db_dir.is_dir():
        raise FileNotFoundError(f'数据库目录不存在：{db_dir}')
    keys = json.loads(keys_path.read_text(encoding='utf-8'))
    return Profile(root=base, db_dir=db_dir, keys=keys)


SEARCH_ROOTS = ('Desktop', 'Downloads', 'Documents', '.')


def _profile_ok(path: Path) -> bool:
    return (path / 'config.json').is_file() and (path / 'all_keys.json').is_file()


def _data_dir(path: Path) -> Path | None:
    """Return a db_storage folder if the path looks like WeChat 4.x data."""
    if path.name == 'db_storage' and path.is_dir():
        return path
    for candidate in (path / 'db_storage', path / 'xwechat_files'):
        if (candidate / 'db_storage').is_dir():
            return candidate / 'db_storage'
    return None


def discover(explicit: str | os.PathLike | None = None) -> dict:
    """Look for the key folder in the usual places, without scanning the whole disk."""
    checked: list[str] = []
    data_hits: list[str] = []

    def report(found: Path | None, data: Path | None = None, note: str = '') -> dict:
        profile = found
        db_dir = None
        if profile:
            try:
                db_dir = str(json.loads((profile / 'config.json').read_text(encoding='utf-8')).get('db_dir', ''))
            except Exception:
                db_dir = None
        return {
            'found': bool(profile),
            'profile': str(profile) if profile else None,
            'db_dir': db_dir,
            'data_dir': str(data) if data else None,
            'checked': checked,
            'message': note or ('已自动找到密钥' if profile else '没有找到密钥文件，请选择密钥目录'),
        }

    if explicit:
        path = Path(str(explicit)).expanduser()
        checked.append(str(path))
        if _profile_ok(path):
            return report(path, note='已使用指定目录')
        data = _data_dir(path)
        if data:
            return report(None, data, '这个目录是微信数据，但缺少 all_keys.json / config.json')

    env = os.environ.get(PROFILE_ENV)
    if env:
        path = Path(env).expanduser()
        checked.append(str(path))
        if _profile_ok(path):
            return report(path, note='已从环境变量读取密钥目录')

    home = Path.home()
    direct = [home / '.wechat-cli', home / 'wechat-cli']
    for path in direct:
        checked.append(str(path))
        if _profile_ok(path):
            return report(path)

    for root_name in SEARCH_ROOTS:
        root = (home / root_name).resolve()
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith('.'):
                continue
            checked.append(str(child))
            if _profile_ok(child):
                return report(child, note='已自动找到密钥目录')
            data = _data_dir(child)
            if data:
                data_hits.append(str(data))

    if data_hits:
        return report(None, Path(data_hits[0]),
                      '找到了微信聊天数据，但没有找到解密密钥（all_keys.json）')
    return report(None)
