"""Locate WeChat 4.x data and refresh its per-database keys (Windows, read-only).

WeChat 4.x keeps each SQLCipher database key in an obfuscated configuration
blob inside the running ``Weixin.exe`` process.  This module reads process
memory (no injection, no writes to WeChat), verifies every candidate key against
the database's page-1 HMAC, and writes only verified keys to the local profile
directory (``~/.wechat-cli`` by default).  Keys are never logged or returned to
callers; callers receive only counts and file names.
"""
from __future__ import annotations

import ctypes
import csv
import hashlib
import hmac
import json
import os
import re
import shutil
import struct
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .config import PROFILE_ENV, wechat_data_dirs
from .source import SourceError

PAGE = 4096
SALT_SZ = 16
KEY_SZ = 32
NEEDLE = b'com.Tencent.WCDB.Config.Cipher'
XOR_MASK = bytes.fromhex(
    'd2c7442458020000004889442450488b'
    '450048844c2448488944254048584c24'
)
BLOB_MAX = 1024
MAX_USER = 0x0000_8000_0000_0000
HEX_LITERAL = re.compile(rb"[xX]'([0-9a-fA-F]{64,192})'")
READABLE = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
CHUNK = 2 * 1024 * 1024


class MBI(ctypes.Structure):
    _fields_ = [
        ('BaseAddress', ctypes.c_uint64), ('AllocationBase', ctypes.c_uint64),
        ('AllocationProtect', ctypes.c_uint32), ('_pad1', ctypes.c_uint32),
        ('RegionSize', ctypes.c_uint64), ('State', ctypes.c_uint32),
        ('Protect', ctypes.c_uint32), ('Type', ctypes.c_uint32), ('_pad2', ctypes.c_uint32),
    ]


def _kernel32():
    if os.name != 'nt':
        raise SourceError('自动提取微信密钥仅支持 Windows；请手动指定密钥目录。')
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_uint32
    k32.ReadProcessMemory.argtypes = [
        ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p,
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
    ]
    k32.ReadProcessMemory.restype = ctypes.c_uint32
    k32.VirtualQueryEx.argtypes = [
        ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t,
    ]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    return k32


def verify_page1(enc_key: bytes, page1: bytes) -> bool:
    """Verify a 32-byte SQLCipher key against a database's first page."""
    if len(page1) < PAGE or len(enc_key) != KEY_SZ:
        return False
    salt = page1[:SALT_SZ]
    mac_key = hashlib.pbkdf2_hmac('sha512', enc_key, bytes(value ^ 0x3A for value in salt), 2, 32)
    tag = hmac.digest(mac_key, page1[SALT_SZ:PAGE - 64] + struct.pack('<I', 1), 'sha512')
    return hmac.compare_digest(tag, page1[PAGE - 64:PAGE])


def collect_db_files(db_dir: Path) -> list[dict]:
    """Read the first page of every database under ``db_dir`` (read-only)."""
    items: list[dict] = []
    for path in sorted(Path(db_dir).rglob('*.db')):
        if not path.is_file():
            continue
        try:
            size = path.stat().st_size
            if size < PAGE:
                continue
            with path.open('rb') as handle:
                page1 = handle.read(PAGE)
        except OSError:
            continue
        relative = str(path.relative_to(db_dir)).replace('/', '\\')
        items.append({
            'rel': relative, 'path': path, 'size': size,
            'salt': page1[:SALT_SZ].hex(), 'page1': page1,
        })
    return items


def _tasklist(image: str) -> list[tuple[int, int]]:
    """Running processes for one image name, ordered by memory size."""
    try:
        result = subprocess.run(
            ['tasklist', '/FI', f'IMAGENAME eq {image}', '/FO', 'CSV', '/NH'],
            capture_output=True, text=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except OSError:
        return []
    pids: list[tuple[int, int]] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line or line.upper().startswith('INFO:'):
            continue
        row = next(csv.reader([line]), None)
        if not row or len(row) < 5:
            continue
        try:
            pid = int(row[1])
        except ValueError:
            continue
        digits = ''.join(ch for ch in row[4] if ch.isdigit())
        pids.append((pid, int(digits or 0)))
    pids.sort(key=lambda item: item[1], reverse=True)
    return pids


def weixin_pids() -> list[tuple[int, int]]:
    """Running WeChat 4.x (``Weixin.exe``) process IDs, largest first."""
    return _tasklist('Weixin.exe')


def wechat3_pids() -> list[tuple[int, int]]:
    """Running WeChat 3.x (``WeChat.exe``) process IDs, largest first."""
    return _tasklist('WeChat.exe')


def process_snapshot() -> list[dict]:
    """Both 4.x and 3.x processes, for discovery and the diagnostics bundle."""
    rows = []
    for name, getter in (('Weixin.exe', weixin_pids), ('WeChat.exe', wechat3_pids)):
        for pid, memory in getter():
            rows.append({'name': name, 'pid': pid,
                         'memory_mb': round(memory / 1024) if memory else None})
    return rows


def _read_mem(k32, handle, address: int, size: int) -> bytes | None:
    if size <= 0:
        return b''
    buffer = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(handle, ctypes.c_uint64(address), buffer, size, ctypes.byref(got))
    if not ok:
        return None
    return buffer.raw[:got.value]


def _enum_regions(k32, handle) -> list[tuple[int, int]]:
    regions = []
    address = 0
    mbi = MBI()
    size_struct = ctypes.sizeof(mbi)
    while address < 0x7FFFFFFFFFFF:
        if k32.VirtualQueryEx(handle, ctypes.c_uint64(address), ctypes.byref(mbi), size_struct) == 0:
            break
        if (mbi.State == 0x1000 and (mbi.Protect & 0xFF) in READABLE
                and not (mbi.Protect & 0x100) and 0 < mbi.RegionSize < 500 * 1024 * 1024):
            regions.append((mbi.BaseAddress, mbi.RegionSize))
        nxt = mbi.BaseAddress + mbi.RegionSize
        if nxt <= address:
            break
        address = nxt
    return regions


def _chunks(k32, handle, regions, overlap: int = 0):
    for base, size in regions:
        offset = 0
        tail = b''
        tail_base = base
        while offset < size:
            take = min(CHUNK, size - offset)
            chunk = _read_mem(k32, handle, base + offset, take) or b''
            data_base = tail_base if tail else base + offset
            data = tail + chunk
            if data:
                yield data_base, data
                if overlap:
                    tail = data[-overlap:]
                    tail_base = data_base + len(data) - len(tail)
                else:
                    tail = b''
                    tail_base = base + offset + take
            else:
                tail = b''
                tail_base = base + offset + take
            offset += take


def _xor_repeat(data: bytes, mask: bytes) -> bytes:
    return bytes(value ^ mask[index % len(mask)] for index, value in enumerate(data))


def _blob_candidates(blob: bytes):
    if not blob or len(blob) > BLOB_MAX:
        return
    decoded = _xor_repeat(blob, XOR_MASK)
    seen = set()
    for match in HEX_LITERAL.finditer(decoded):
        run = match.group(1).decode('ascii').lower()
        starts = [0]
        if len(run) > 96:
            starts.extend(range(0, len(run) - 63, 32))
            starts.append(len(run) - 64)
        for start in dict.fromkeys(starts):
            if start < 0 or start + 64 > len(run):
                continue
            enc_hex = run[start:start + 64]
            try:
                enc_key = bytes.fromhex(enc_hex)
            except ValueError:
                continue
            if len(set(enc_key)) < 15 or enc_key in (b'\x00' * 32, b'\xff' * 32):
                continue
            embedded_salt = run[start + 64:start + 96] if start + 96 <= len(run) else None
            item = (enc_hex, embedded_salt)
            if item not in seen:
                seen.add(item)
                yield enc_hex, embedded_salt


def scan_runtime(db_files: list[dict], target_salts: set[str], log=None) -> dict[str, str]:
    """Return ``salt_hex -> enc_key_hex`` for target salts verified against page 1."""
    page_by_salt = {item['salt']: item['page1'] for item in db_files}
    matched: dict[str, str] = {}
    remaining = set(target_salts)
    pids = weixin_pids()
    if not remaining:
        return matched
    if not pids:
        if wechat3_pids():
            raise SourceError(
                '检测到微信 3.x（WeChat.exe）正在运行；当前只支持微信 4.x 自动解密。'
                '请升级到微信 4.x，或用「手动指定」填写 4.x 的 db_storage 目录。')
        raise SourceError('没有发现运行中的微信（Weixin.exe）。请先登录电脑版微信，并保持微信运行后再试。')
    started = time.time()
    k32 = _kernel32()
    if log:
        log(f'正在只读扫描 {len(pids)} 个微信进程（约 {sum(mem for _, mem in pids) // 1024} MB）…')
    counts = {'needles': 0, 'nodes': 0, 'candidates': 0, 'blobs': 0}

    handles = []
    region_map = {}
    denied = 0
    for pid, _memory in pids:
        handle = k32.OpenProcess(0x0010 | 0x0400, False, pid)
        if not handle:
            denied += 1
            continue
        handles.append((pid, handle))
        region_map[pid] = _enum_regions(k32, handle)
    if not handles:
        raise SourceError(
            f'无法读取微信进程内存（权限不足，{denied} 个进程全部拒绝访问）。'
            '请用与微信相同的权限运行本程序，例如都普通启动或都以管理员身份启动。')

    try:
        needle_addrs: set[int] = set()
        for pid, handle in handles:
            for base, data in _chunks(k32, handle, region_map[pid]):
                position = data.find(NEEDLE)
                while position >= 0:
                    needle_addrs.add(base + position)
                    position = data.find(NEEDLE, position + 1)
        counts['needles'] = len(needle_addrs)
        if not needle_addrs:
            return matched

        pair_patterns = [struct.pack('<Q', address) + struct.pack('<Q', len(NEEDLE))
                         for address in needle_addrs]
        seen_candidates: set[tuple[str, str | None]] = set()

        def try_candidate(enc_hex: str, embedded_salt: str | None) -> None:
            if not remaining:
                return
            enc_key = bytes.fromhex(enc_hex)
            targets = [embedded_salt] if embedded_salt in remaining else list(remaining)
            for salt_hex in targets:
                if salt_hex not in remaining:
                    continue
                page1 = page_by_salt.get(salt_hex)
                if page1 and verify_page1(enc_key, page1):
                    matched[salt_hex] = enc_hex
                    remaining.discard(salt_hex)
                    if log:
                        log(f'已校验 {len(matched)}/{len(target_salts)} 个数据库密钥…')

        for pid, handle in handles:
            if not remaining:
                break
            for base, data in _chunks(k32, handle, region_map[pid], overlap=0x80):
                if not remaining:
                    break
                for pattern in pair_patterns:
                    position = data.find(pattern)
                    while position >= 0:
                        if not remaining:
                            break
                        node_base = base + position - 0x10
                        node = _read_mem(k32, handle, node_base, 0x50)
                        if node and len(node) >= 0x40:
                            ptr_at_10 = struct.unpack_from('<Q', node, 0x10)[0]
                            len_at_18 = struct.unpack_from('<Q', node, 0x18)[0]
                            if ptr_at_10 in needle_addrs and len_at_18 == len(NEEDLE):
                                counts['nodes'] += 1
                                config_ptr = struct.unpack_from('<Q', node, 0x28)[0]
                                if 0x10000 <= config_ptr < MAX_USER:
                                    obj = _read_mem(k32, handle, config_ptr + 0x88, 0x28)
                                    if obj and len(obj) >= 0x18:
                                        data_ptr = struct.unpack_from('<Q', obj, 0x8)[0]
                                        data_len = struct.unpack_from('<Q', obj, 0x10)[0]
                                        if 0 < data_len <= BLOB_MAX and 0x10000 <= data_ptr < MAX_USER:
                                            blob = _read_mem(k32, handle, data_ptr, int(data_len))
                                            if blob and len(blob) == data_len:
                                                counts['blobs'] += 1
                                                for candidate in _blob_candidates(blob):
                                                    if candidate in seen_candidates:
                                                        continue
                                                    seen_candidates.add(candidate)
                                                    counts['candidates'] += 1
                                                    try_candidate(*candidate)
                        position = data.find(pattern, position + 1)
    finally:
        for _pid, handle in handles:
            k32.CloseHandle(handle)

    if log:
        log(f'扫描完成（{time.time() - started:.1f}s）：匹配 {len(matched)}/{len(target_salts)} 个密钥。')
    return matched


def _default_profile_root() -> Path:
    return Path(os.environ.get(PROFILE_ENV) or (Path.home() / '.wechat-cli')).expanduser()


def _configured_db_dir(profile_dir: Path) -> Path | None:
    config_path = profile_dir / 'config.json'
    if not config_path.is_file():
        return None
    try:
        data = json.loads(config_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    value = data.get('db_dir') if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(os.path.expandvars(value)).expanduser()
    return path if path.is_dir() else None


def _resolve_db_dir(db_dir, profile_dir: Path) -> Path | None:
    """Pick a data directory, revalidating every remembered path first."""
    from . import discovery
    if db_dir:
        path = Path(db_dir).expanduser()
        if path.is_dir():
            # Accept db_storage, an account folder, or an xwechat_files root.
            resolved = [item for item in discovery.probe_wechat(path, 'explicit', '手动指定')
                        if item.usable]
            if resolved:
                return sorted(resolved, key=lambda item: item.sort_key())[0].path
        return None
    configured = _configured_db_dir(profile_dir)
    if configured is not None and collect_db_files(configured):
        return configured
    report = discovery.discover_wechat()
    best = report.best(('wechat4',))
    if best is not None:
        return best.path
    for candidate in wechat_data_dirs():
        if collect_db_files(candidate):
            return candidate
    return None


def extract_profile(db_dir=None, profile_dir=None, log=None) -> dict:
    """Locate WeChat data, extract missing/stale keys, and save the profile.

    Returns counts and paths only; extracted key material stays in memory and
    is written to ``all_keys.json`` without being logged or returned.
    """
    profile = Path(profile_dir).expanduser() if profile_dir else _default_profile_root()
    resolved_dir = _resolve_db_dir(db_dir, profile)
    if resolved_dir is None:
        from . import discovery
        report = discovery.discover_wechat(explicit=db_dir)
        three_x = report.best(('wechat3',))
        if three_x is not None:
            raise SourceError(
                f'检测到微信 3.x 数据（{three_x.path}）；当前只支持微信 4.x 自动解密。'
                '请升级到微信 4.x，或用「手动指定」填写 4.x 的 db_storage 目录。')
        detail = report.summary()
        message = '没有找到微信数据目录。'
        if detail:
            message += f'已检查：{detail}。'
        message += '请先登录电脑版微信并同步消息，再重试；也可以点「手动指定」填写 db_storage 目录。'
        raise SourceError(message)
    db_files = collect_db_files(resolved_dir)
    if not db_files:
        raise SourceError(f'目录里没有找到微信数据库：{resolved_dir}')

    keys_path = profile / 'all_keys.json'
    existing: dict = {}
    if keys_path.is_file():
        try:
            loaded = json.loads(keys_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, ValueError):
            existing = {}

    valid: dict[str, dict] = {}
    targets: list[dict] = []
    for item in db_files:
        record = existing.get(item['rel'])
        ok = False
        if isinstance(record, dict) and record.get('salt') == item['salt']:
            try:
                ok = verify_page1(bytes.fromhex(str(record.get('enc_key', ''))), item['page1'])
            except ValueError:
                ok = False
        if ok:
            valid[item['rel']] = record
        else:
            targets.append(item)

    matched: dict[str, str] = {}
    if targets:
        if log:
            log(f'已有 {len(valid)}/{len(db_files)} 个数据库密钥有效，需要提取 {len(targets)} 个。')
        target_salts = {item['salt'] for item in targets}
        matched = scan_runtime(db_files, target_salts, log=log)

    resolved = [item for item in targets if item['salt'] in matched]
    if targets and not resolved:
        raise SourceError('没有在微信进程内存中找到可用密钥（可能未登录或微信版本不匹配）。'
                          '请先登录电脑版微信并保持运行，然后再试。')

    current_rels = {item['rel'] for item in db_files}
    merged = {key: value for key, value in existing.items() if key not in current_rels}
    for rel, record in valid.items():
        merged[rel] = record
    for item in resolved:
        merged[item['rel']] = {
            'enc_key': matched[item['salt']],
            'salt': item['salt'],
            'size_mb': round(item['size'] / 1048576, 1),
        }

    profile.mkdir(parents=True, exist_ok=True)
    backups: list[str] = []
    if resolved:
        if keys_path.is_file():
            stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
            backup = keys_path.with_name(f'{keys_path.name}.bak-{stamp}')
            suffix = 2
            while backup.exists():
                backup = keys_path.with_name(f'{keys_path.name}.bak-{stamp}-{suffix}')
                suffix += 1
            shutil.copy2(keys_path, backup)
            backups.append(backup.name)
        temp = keys_path.with_name(keys_path.name + '.tmp')
        temp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(keys_path)
    elif not keys_path.is_file():
        keys_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding='utf-8')

    config_path = profile / 'config.json'
    config_data: dict = {}
    if config_path.is_file():
        try:
            old = json.loads(config_path.read_text(encoding='utf-8'))
            if isinstance(old, dict):
                config_data = old
        except (OSError, ValueError):
            config_data = {}
    config_data['db_dir'] = str(resolved_dir)
    temp_config = config_path.with_name(config_path.name + '.tmp')
    temp_config.write_text(json.dumps(config_data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp_config.replace(config_path)

    # Re-verify from disk so the UI never reports success for unreadable keys.
    final: dict = {}
    try:
        loaded = json.loads(keys_path.read_text(encoding='utf-8'))
        if isinstance(loaded, dict):
            final = loaded
    except (OSError, ValueError):
        final = {}
    ok_count = 0
    unresolved: list[str] = []
    for item in db_files:
        record = final.get(item['rel'])
        ok = False
        if isinstance(record, dict) and record.get('salt') == item['salt']:
            try:
                ok = verify_page1(bytes.fromhex(str(record.get('enc_key', ''))), item['page1'])
            except ValueError:
                ok = False
        if ok:
            ok_count += 1
        else:
            unresolved.append(Path(item['rel'].replace('\\', '/')).name)

    if ok_count == 0:
        raise SourceError('未能保存有效的微信密钥，请检查密钥目录权限后重试。')

    if unresolved:
        detail = '、'.join(unresolved[:6]) + (' 等' if len(unresolved) > 6 else '')
        message = f'已验证 {ok_count}/{len(db_files)} 个数据库密钥；仍有 {len(unresolved)} 个未提取：{detail}。'
    elif resolved:
        message = f'已从微信提取并保存 {len(resolved)} 个密钥，共验证 {ok_count}/{len(db_files)} 个数据库。'
    else:
        message = f'密钥已是最新：{ok_count}/{len(db_files)} 个数据库验证通过。'

    return {
        'profile': str(profile.resolve()),
        'db_dir': str(resolved_dir),
        'total': len(db_files),
        'verified': ok_count,
        'already_valid': len(valid),
        'extracted': len(resolved),
        'unresolved': unresolved,
        'backups': backups,
        'message': message,
    }
