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


def discover(explicit: str | os.PathLike | None = None) -> dict:
    """Find a usable profile without opening any database."""
    checked: list[str] = []
    data_hits: list[Path] = []
    errors: list[str] = []

    def report(profile: Profile | None, data: Path | None = None, note: str = '') -> dict:
        return {
            'found': profile is not None,
            'profile': str(profile.root.resolve()) if profile else None,
            'db_dir': str(profile.db_dir) if profile else None,
            'data_dir': str(data) if data else None,
            'checked': checked,
            'message': note or '没有找到密钥文件，请选择密钥目录。',
        }

    def usable(path: Path) -> Profile | None:
        try:
            return load_profile(path)
        except (OSError, ValueError) as error:
            errors.append(str(error))
            return None

    if explicit:
        path = Path(explicit).expanduser()
        checked.append(str(path))
        if _profile_ok(path):
            profile = usable(path)
            return report(profile, note='已使用指定目录' if profile else errors[-1])
        return report(None, _data_dir(path), '指定目录须同时包含 config.json 和 all_keys.json。')

    home = Path.home()
    direct = [home / '.wechat-cli', home / 'wechat-cli']
    if env := os.environ.get(PROFILE_ENV):
        direct.insert(0, Path(env).expanduser())
    for path in direct:
        checked.append(str(path))
        if _profile_ok(path) and (profile := usable(path)):
            return report(profile, note='已找到可用的密钥目录')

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
            checked.append(str(child))
            if _profile_ok(child) and (profile := usable(child)):
                return report(profile, note='已找到可用的密钥目录')
            if data := _data_dir(child):
                data_hits.append(data)

    if errors:
        return report(None, note=errors[0])
    if data_hits:
        return report(None, data_hits[0], '找到了微信数据目录，请指定对应的密钥目录。')
    return report(None)
