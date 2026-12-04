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
