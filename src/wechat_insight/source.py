"""Read a single WeChat conversation straight out of the encrypted local database.

Only reads files on this machine. Keys stay in memory; nothing is uploaded.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import sqlite3
import struct
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from Cryptodome.Cipher import AES

from .config import Profile

PAGE = 4096
PAYLOAD = 4016
SQLITE_MAGIC = b'SQLite format 3\x00'
TZ = 'Asia/Shanghai'
WXID = re.compile(r'^(wxid_[0-9A-Za-z]+)')
SHARD_FILE = re.compile(r'^message_(\d+)\.db$', re.IGNORECASE)


class SourceError(RuntimeError):
    pass


def _checksum(chunk: bytes, state: tuple[int, int], little_endian: bool) -> tuple[int, int]:
    first, second = state
    order = '<II' if little_endian else '>II'
    for left, right in struct.iter_unpack(order, chunk):
        first = (first + left + second) & 0xFFFFFFFF
        second = (second + right + first) & 0xFFFFFFFF
    return first, second


def _signature(path: Path):
    try:
        stat = path.stat()
        return stat.st_size, stat.st_mtime_ns
    except FileNotFoundError:
        return None


def _snapshot(path: Path) -> tuple[bytes, bytes]:
    """Read the database and its WAL with a stable signature, then re-verify."""
    wal = path.with_name(path.name + '-wal')
    for _ in range(3):
        before = _signature(path), _signature(wal)
        data = path.read_bytes()
        try:
            log = wal.read_bytes()
        except FileNotFoundError:
            log = b''
        if before == (_signature(path), _signature(wal)):
            return data, log
    raise SourceError('微信数据库正在写入，请关闭微信后重试，或稍后再试。')


def _read_wal(log: bytes) -> tuple[dict[int, bytes], int | None]:
    if not log:
        return {}, None
    if len(log) < 32:
        raise SourceError('数据库事务日志长度异常。')
    magic, _, page_size = struct.unpack_from('>III', log)
    if magic not in (0x377F0682, 0x377F0683) or page_size != PAGE:
        raise SourceError('事务日志格式未识别，可能不是微信 4.x 数据库。')
    little = magic == 0x377F0682
    state = _checksum(log[:24], (0, 0), little)
    if state != struct.unpack_from('>II', log, 24):
        raise SourceError('事务日志头部校验失败，数据库可能在写入中。')
    frames: dict[int, bytes] = {}
    pending: dict[int, bytes] = {}
    size = None
    for offset in range(32, len(log) - PAGE - 23, PAGE + 24):
        header = log[offset:offset + 24]
        if header[8:16] != log[16:24]:
            break
        page = log[offset + 24:offset + 24 + PAGE]
        state = _checksum(page, _checksum(header[:8], state, little), little)
        if state != struct.unpack_from('>II', header, 16):
            break
        number, commit = struct.unpack_from('>II', header)
        if not number:
            break
        pending[number] = page
        if commit:
            frames.update(pending)
            frames = {n: p for n, p in frames.items() if n <= commit}
            pending.clear()
            size = commit
    return frames, size


def open_database(path: Path, record: dict, stats: dict | None = None) -> sqlite3.Connection:
    """Decrypt an SQLCipher 4 database (WeChat 4.x) into an in-memory connection."""
    data, log = _snapshot(path)
    key = bytes.fromhex(record['enc_key'])
    salt = data[:16]
    if salt != bytes.fromhex(record['salt']) or len(data) % PAGE:
        raise SourceError(f'{path.name} 与密钥文件不匹配，请重新提取密钥。')
    mac_key = hashlib.pbkdf2_hmac('sha512', key, bytes(v ^ 0x3A for v in salt), 2, 32)
    frames, size = _read_wal(log)
    if stats is not None:
        stats['wal_pages'] = len(frames)
    db_size = size or len(data) // PAGE

    def decrypt(page: bytes, number: int) -> bytes:
        start = 16 if number == 1 else 0
        tag = hmac.digest(mac_key, page[start:4032] + struct.pack('<I', number), 'sha512')
        if not hmac.compare_digest(tag, page[4032:]):
            raise SourceError(f'{path.name} 第 {number} 页校验失败，密钥可能已过期。')
        plain = AES.new(key, AES.MODE_CBC, page[PAYLOAD:4032]).decrypt(page[start:PAYLOAD])
        return (SQLITE_MAGIC if number == 1 else b'') + plain + bytes(80)

    plain = bytearray(db_size * PAGE)
    for number in range(1, db_size + 1):
        start = (number - 1) * PAGE
        page = frames.get(number, data[start:start + PAGE])
        if number > 1 and len(page) == PAGE and not any(page):
            continue
        plain[start:start + PAGE] = decrypt(page, number)
    plain[18:20] = b'\x01\x01'
    connection = sqlite3.connect(':memory:')
    connection.deserialize(bytes(plain))
    connection.execute('PRAGMA query_only=ON')
    return connection


@dataclass
class Conversation:
    wxid: str
    remark: str
    nickname: str
    frame: pd.DataFrame
    shards: list[str]
    wal_pages: int
    missing_shards: list[str] = field(default_factory=list)
    failed_shards: list[str] = field(default_factory=list)
    loaded_shards: list[str] = field(default_factory=list)


class Source:
    def __init__(self, profile: Profile):
        self.profile = profile
        self._contacts = None
        self._self_wxid = None
        self._chatted: set[str] | None = None
        match = WXID.match(profile.db_dir.parent.name)
        if match:
            self._self_wxid = match.group(1)

    def _path(self, relative: str) -> Path:
        return self.profile.db_dir / Path(relative.replace('\\', '/'))

    def _db(self, relative: str, stats: dict | None = None) -> sqlite3.Connection:
        record = self.profile.key_for(relative)
        if not record:
            raise SourceError(f'密钥文件里没有 {relative}，无法读取。')
        path = self._path(relative)
        if not path.is_file():
            raise SourceError(f'数据库文件不存在：{path}')
        return open_database(path, record, stats)

    def _chatted_md5(self) -> set[str]:
        """Table names in the message shards reveal who actually has history."""
        if self._chatted is not None:
            return self._chatted
        found: set[str] = set()
        for relative in self._shards():
            try:
                connection = self._db(relative)
            except SourceError:
                continue
            try:
                for (name,) in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'"):
                    found.add(name[4:])
            finally:
                connection.close()
        self._chatted = found
        return found

    def contacts(self) -> list[dict]:
        if self._contacts is None:
            connection = self._db('contact\\contact.db')
            try:
                rows = connection.execute(
                    "SELECT username, remark, nick_name, alias FROM contact "
                    "WHERE username NOT LIKE '%@chatroom' AND (remark <> '' OR nick_name <> '') "
                    "ORDER BY remark, nick_name"
                ).fetchall()
            finally:
                connection.close()
            chatted = self._chatted_md5()
            self._contacts = [
                {'wxid': wxid, 'remark': remark or '', 'nickname': nick or '',
                 'label': remark or nick or alias or wxid}
                for wxid, remark, nick, alias in rows
                if hashlib.md5(wxid.encode()).hexdigest() in chatted
            ]
        return self._contacts

    def find(self, query: str) -> dict:
        if not query:
            raise SourceError('请提供联系人的备注名或昵称。')
        contacts = self.contacts()
        query_key = query.casefold()
        for contact in contacts:
            if query_key == contact['wxid'].casefold():
                return contact
        exact = [c for c in contacts if query_key in (c['label'].casefold(), c['nickname'].casefold())]
        matches = exact or [c for c in contacts
                            if query_key in c['label'].casefold() or query_key in c['nickname'].casefold()]
        if not matches:
            raise SourceError(f'没有找到匹配“{query}”的联系人。')
        if len(matches) > 1:
            raise SourceError(f'“{query}”匹配多个联系人，请从下拉列表选择，或输入完整微信 ID。')
        return matches[0]

    def _shard_paths(self) -> list[tuple[int, str]]:
        """Discover numbered message shards on disk (message_0.db, message_1.db, ...)."""
        directory = self.profile.db_dir / 'message'
        try:
            names = [entry.name for entry in directory.iterdir() if entry.is_file()]
        except OSError:
            return []
        found = []
        for name in names:
            match = SHARD_FILE.match(name)
            if match:
                found.append((int(match.group(1)), f'message\\{name}'))
        return sorted(found)

    def _shards(self) -> list[str]:
        return [relative for _, relative in self._shard_paths()]

    @staticmethod
    def _shard_stem(relative: str) -> str:
        name = relative.replace('\\', '/').rsplit('/', 1)[-1]
        return name[:-3] if name.lower().endswith('.db') else name

    def missing_key_shards(self) -> list[str]:
        """Shard stems that exist on disk but have no cached key at all."""
        return [self._shard_stem(relative) for _, relative in self._shard_paths()
                if not self.profile.key_for(relative)]

    def conversation(self, query: str) -> Conversation:
        contact = self.find(query)
        wxid = contact['wxid']
        table = 'Msg_' + hashlib.md5(wxid.encode()).hexdigest()
        rows, shards, wal_pages = [], [], 0
        loaded, missing, failed = [], [], []
        for relative in self._shards():
            stem = self._shard_stem(relative)
            if not self.profile.key_for(relative):
                missing.append(stem)
                continue
            stats = {}
            try:
                connection = self._db(relative, stats)
            except SourceError:
                failed.append(stem)
                continue
            try:
                loaded.append(stem)
                if not connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone():
                    continue
                shards.append(stem)
                wal_pages += stats.get('wal_pages', 0)
                rows.extend((stem, *row) for row in connection.execute(
                    f'''SELECT m.local_id, m.server_id, m.create_time, m.sort_seq,
                        n.user_name, m.local_type,
                        CASE WHEN m.local_type = 1 THEN m.message_content END
                        FROM {table} AS m LEFT JOIN Name2Id AS n ON n.rowid = m.real_sender_id
                        ORDER BY m.create_time, m.sort_seq, m.local_id'''
                ).fetchall())
            finally:
                connection.close()
        if not rows:
            hint = ''
            skipped = []
            if missing:
                skipped.append(f'{len(missing)} 个分库缺少密钥（{"、".join(missing)}）')
            if failed:
                skipped.append(f'{len(failed)} 个分库密钥失效或无法读取（{"、".join(failed)}）')
            if skipped:
                hint = f'；另有 {"；".join(skipped)}，结果可能不完整。'
            raise SourceError(f'“{contact["label"]}”在本机记录中没有聊天数据{hint}')
        frame = pd.DataFrame(rows, columns=['shard', 'local', 'server', 'ts', 'sort', 'account', 'kind', 'body'])
        frame = (frame.drop_duplicates(['shard', 'local'])
                 .sort_values(['ts', 'sort', 'shard', 'local'])
                 .reset_index(drop=True))
        frame['dt'] = pd.to_datetime(frame.ts, unit='s', utc=True).dt.tz_convert(TZ)
        candidates = frame.loc[frame.account.ne(wxid) & frame.account.ne(''), 'account']
        self_wxid = self._self_wxid if self._self_wxid in set(candidates) else (
            candidates.mode().iat[0] if not candidates.empty else None)
        frame['sender'] = frame.account.map({self_wxid: '我', wxid: '对方'})
        return Conversation(wxid=wxid, remark=contact['remark'], nickname=contact['nickname'],
                            frame=frame, shards=shards, wal_pages=wal_pages,
                            missing_shards=missing, failed_shards=failed, loaded_shards=loaded)
