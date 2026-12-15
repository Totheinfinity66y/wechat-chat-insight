"""QQ NT (QQ 9.x) as a first-class data source for Chat Journal.

Everything WeChat needs a profile + keys directory for, QQ gets by auto-discovery:

* the data root comes from ``UserDataInfo.ini`` (``[UserDataSet] UserDataSavePath``);
* the account is the ``<uin>/nt_qq/nt_db`` folder that actually holds ``nt_msg.db``;
* the 16-byte SQLCipher passphrase is read from ``QQ_INSIGHT_KEY``, a key file, or a
  few well-known locations (run ``python -m wechat_insight qq-key`` once to extract it).

The DB is decrypted in memory only; the passphrase and message bodies never leave
this process.  The returned frames follow the exact tidy contract
``local, server, ts, sort, account, kind, body, dt, sender`` used by ``analysis``.
"""
from __future__ import annotations

import configparser
import hashlib
import hmac
import os
import re
import sqlite3
import struct
import threading
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from Cryptodome.Cipher import AES

from .source import Conversation, SourceError

TZ = "Asia/Shanghai"

# ---------------------------------------------------------------- container ----

HEADER_SIZE = 1024
PAGE_SIZE = 4096
IV_SIZE = 16
SQLITE_MAGIC = b"SQLite format 3\x00"
_DIGEST = {"sha1": 20, "sha256": 32, "sha512": 64}
_KDFS = ("sha512", "sha256", "sha1")
_ITERS = (4000, 1000, 256000)


def _reserve(digest_size: int) -> int:
    return (IV_SIZE + digest_size + 15) // 16 * 16


def _aes_key(passphrase: bytes, salt: bytes, kdf: str, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac(kdf, passphrase, salt, iterations, 32)


def _plain_page1(db: bytes, key: bytes, reserve: int) -> bytes | None:
    page = db[:PAGE_SIZE]
    if len(page) < PAGE_SIZE:
        return None
    enc_len = PAGE_SIZE - IV_SIZE - reserve
    ciphertext = page[IV_SIZE:IV_SIZE + enc_len]
    iv = page[IV_SIZE + enc_len:IV_SIZE + enc_len + IV_SIZE]
    if len(iv) < IV_SIZE:
        return None
    body = AES.new(key, AES.MODE_CBC, iv).decrypt(ciphertext)
    plain = SQLITE_MAGIC + body + bytes(reserve)
    if plain[:16] != SQLITE_MAGIC or plain[16:18] != struct.pack(">H", PAGE_SIZE):
        return None
    return plain


def find_parameters(db: bytes, passphrase: bytes) -> tuple[str, int, int]:
    if len(db) < PAGE_SIZE or len(db) % PAGE_SIZE:
        raise SourceError("QQ 数据库结构异常：去掉 1024 字节头后不是 4096 的整数倍。")
    salt = db[:IV_SIZE]
    for kdf in _KDFS:
        for iterations in _ITERS:
            key = _aes_key(passphrase, salt, kdf, iterations)
            for digest in _DIGEST.values():
                reserve = _reserve(digest)
                if _plain_page1(db, key, reserve) is not None:
                    return kdf, iterations, reserve
    raise SourceError("无法用这个密钥解开 QQ 数据库（密钥已过期或数据库格式改变）。")


def decrypt(raw: bytes, passphrase: str) -> tuple[bytes, dict]:
    if len(raw) <= HEADER_SIZE:
        raise SourceError("文件太小，不像是 QQ NT 数据库。")
    db = raw[HEADER_SIZE:]
    kdf, iterations, reserve = find_parameters(db, passphrase.encode("utf-8"))
    salt = db[:IV_SIZE]
    key = _aes_key(passphrase.encode("utf-8"), salt, kdf, iterations)
    pages = len(db) // PAGE_SIZE
    out = bytearray(pages * PAGE_SIZE)
    for index in range(pages):
        page = db[index * PAGE_SIZE:(index + 1) * PAGE_SIZE]
        skip = IV_SIZE if index == 0 else 0
        enc_len = PAGE_SIZE - skip - reserve
        ciphertext = page[skip:skip + enc_len]
        iv = page[skip + enc_len:skip + enc_len + IV_SIZE]
        body = AES.new(key, AES.MODE_CBC, iv).decrypt(ciphertext)
        start = index * PAGE_SIZE
        if index == 0:
            out[start:start + PAGE_SIZE] = SQLITE_MAGIC + body + bytes(reserve)
        else:
            out[start:start + PAGE_SIZE] = body + bytes(reserve)
    out[18:20] = b"\x01\x01"
    return bytes(out), {"kdf": kdf, "iterations": iterations, "reserve": reserve,
                        "pages": pages, "bytes": len(out)}


def verify(raw: bytes, passphrase: str) -> dict | None:
    """Cheap page-1 HMAC check shared with the extractor."""
    if len(raw) <= HEADER_SIZE:
        return None
    db = raw[HEADER_SIZE:]
    if len(db) < PAGE_SIZE or len(db) % PAGE_SIZE:
        return None
    salt = db[:IV_SIZE]
    hmac_salt = bytes(byte ^ 0x3A for byte in salt)
    try:
        aes = hashlib.pbkdf2_hmac("sha512", passphrase.encode(), salt, 4000, 32)
        hk = hashlib.pbkdf2_hmac("sha512", aes, hmac_salt, 2, 32)
    except Exception:
        return None
    for page in ("sha1", "sha256", "sha512"):
        digest = _DIGEST[page]
        reserve = _reserve(digest)
        data_end = PAGE_SIZE - reserve
        message = db[IV_SIZE:data_end] + db[data_end:data_end + IV_SIZE] + (1).to_bytes(4, "little")
        stored = db[data_end + IV_SIZE:data_end + IV_SIZE + digest]
        if hmac.compare_digest(hmac.new(hk, message, page).digest(), stored):
            return {"page": page, "reserve": reserve}
    return None


# ---------------------------------------------------------------- protobuf ----

TEXT_FIELD = 45101
TYPE_FIELD = 45002


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while pos < len(buf):
        byte = buf[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            break
    raise ValueError("bad varint")


def _fields(buf: bytes):
    pos = 0
    while pos < len(buf):
        tag, pos = _varint(buf, pos)
        number, wire = tag >> 3, tag & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            value = buf[pos:pos + 8]; pos += 8
        elif wire == 2:
            length, pos = _varint(buf, pos)
            value = buf[pos:pos + length]; pos += length
        elif wire == 5:
            value = buf[pos:pos + 4]; pos += 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
        yield number, wire, value


def _decode(buf: bytes, depth: int = 0):
    if depth > 24:
        return {}
    out: dict[int, object] = {}
    try:
        fields = list(_fields(buf))
    except ValueError:
        return {}
    for number, wire, value in fields:
        if wire == 2 and isinstance(value, (bytes, bytearray)):
            try:
                text = value.decode("utf-8")
                parsed: object = text if all(ch.isprintable() or ch in "\n\t" for ch in text) else _decode(value, depth + 1)
            except UnicodeDecodeError:
                parsed = _decode(value, depth + 1)
        else:
            parsed = value
        if number in out:
            if not isinstance(out[number], list):
                out[number] = [out[number]]
            out[number].append(parsed)
        else:
            out[number] = parsed
    return out


def _walk(node, field: int, acc: list[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == field and isinstance(value, str) and value:
                acc.append(value)
            else:
                _walk(value, field, acc)
    elif isinstance(node, list):
        for item in node:
            _walk(item, field, acc)


def message_text(body: bytes | None) -> tuple[int, str]:
    if not body:
        return 0, ""
    tree = _decode(bytes(body))
    texts: list[str] = []
    _walk(tree, TEXT_FIELD, texts)
    types: list[int] = []
    _walk(tree, TYPE_FIELD, types)
    return (types[0] if types else 0), "".join(texts).strip()


# ---------------------------------------------------------------- discovery ---

_INI = Path(os.environ.get("QQ_USERDATA_INI", r"C:\Users\Public\Documents\Tencent\QQ\UserDataInfo.ini"))
_KEY_ENV = "QQ_INSIGHT_KEY"
_KEY_FILE_ENV = "QQ_INSIGHT_KEY_FILE"


_INI_ENCODINGS = ("utf-8-sig", "gb18030")
_INI_ERROR: str | None = None


def ini_error() -> str | None:
    """Reason the last ``UserDataInfo.ini`` read failed (for diagnostics only)."""
    return _INI_ERROR


def _read_ini() -> str | None:
    """QQ writes this ini in the system ANSI codepage (GBK/GB18030 on zh-CN

    Windows) or in UTF-8, depending on the machine and the path it stores, so
    never assume one encoding: decode with a fallback chain instead.
    """
    global _INI_ERROR
    try:
        data = _INI.read_bytes()
    except OSError as error:
        _INI_ERROR = f"无法读取 {_INI}：{error.__class__.__name__}"
        return None
    for encoding in _INI_ENCODINGS:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        _INI_ERROR = None
        return os.path.expandvars(text)
    # GB18030 accepts almost every byte; only truly broken files get here.
    _INI_ERROR = f"{_INI} 的解码结果可能不完整"
    return os.path.expandvars(data.decode("utf-8", errors="replace"))


def _windows_root() -> Path | None:
    global _INI_ERROR
    text = _read_ini()
    if text is None:
        return None
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text, source=str(_INI))
        value = parser.get("UserDataSet", "UserDataSavePath", fallback="").strip()
    except (configparser.Error, ValueError) as error:
        _INI_ERROR = f"{_INI} 不是有效的 ini：{error.__class__.__name__}"
        return None
    if not value:
        return None
    path = Path(os.path.expandvars(value)).expanduser()
    return path if path.name.lower() == "tencent files" else path / "Tencent Files"


def data_roots(explicit: str | Path | None = None, home: Path | None = None) -> list[Path]:
    """Every plausible ``Tencent Files`` root, best evidence first."""
    roots: list[Path] = []
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_dir():
            roots.append(path)
    ini_root = _windows_root()
    if ini_root is not None and ini_root.is_dir() and ini_root not in roots:
        roots.append(ini_root)
    from . import discovery
    # Same document/OneDrive/localised scan as the discovery engine, but return
    # every matching root (even one without an account yet) so callers can probe it.
    for root, _source, _confidence in discovery.documents_roots(home):
        for match in discovery.child_scan(root, ('tencent files',), depth=2):
            if match not in roots:
                roots.append(match)
    report = discovery.discover_qq(home=home)
    for candidate in report.ranked(('qq',)):
        if candidate.usable and candidate.path not in roots:
            roots.append(candidate.path)
    legacy = (Path(home) if home is not None else Path.home()) / "Documents" / "Tencent Files"
    if legacy.is_dir() and legacy not in roots:
        roots.append(legacy)
    return roots


@dataclass(frozen=True)
class Account:
    uin: str
    db_dir: Path

    @property
    def db_path(self) -> Path:
        return self.db_dir / "nt_msg.db"


def find_accounts(root: Path | None = None) -> list[Account]:
    roots = [root] if root else data_roots()
    found: list[Account] = []
    for base in roots:
        try:
            entries = sorted(base.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.name.isdigit():
                continue
            db_dir = entry / "nt_qq" / "nt_db"
            if (db_dir / "nt_msg.db").is_file():
                found.append(Account(uin=entry.name, db_dir=db_dir))
    return found


def _candidate_key_files(db_dir: Path | None) -> list[Path]:
    paths = [Path.home() / ".qq-insight" / "key.txt", Path.home() / "qq-work" / "qq_key.txt"]
    if db_dir:
        paths += [db_dir / "qq_key.txt", db_dir.parent / "key.txt"]
    paths.append(Path.cwd() / "qq_key.txt")
    return paths


def load_key(key: str | None = None, key_file: str | Path | None = None,
             db_dir: Path | None = None) -> str:
    if key:
        return key.strip()
    if env := os.environ.get(_KEY_ENV):
        return env.strip()
    candidates = []
    if key_file:
        candidates.append(Path(key_file).expanduser())
    if env_file := os.environ.get(_KEY_FILE_ENV):
        candidates.append(Path(env_file).expanduser())
    candidates += _candidate_key_files(db_dir)
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            return text
    raise SourceError(
        "未找到 QQ 数据库密钥。请登录并保持 QQ 运行，然后在页面顶部点击「提取QQ密钥」；"
        "也可以运行 `python -m wechat_insight qq-key` 自动提取，或设置环境变量 "
        "QQ_INSIGHT_KEY / 用 --qq-key-file 指定密钥文件。"
    )


@dataclass(frozen=True)
class QQProfile:
    account: Account
    key: str

    @property
    def db_path(self) -> Path:
        return self.account.db_path

    @property
    def root(self) -> Path:
        return self.account.db_dir


def locate(db: str | Path | None = None, root: str | Path | None = None,
           uin: str | None = None) -> Account:
    if db:
        path = Path(db).expanduser()
        if not path.is_file():
            raise SourceError(f"指定的 QQ 数据库不存在：{path}")
        return Account(uin=path.parent.parent.parent.name or "?", db_dir=path.parent)
    accounts = find_accounts(Path(root).expanduser() if root else None)
    if uin:
        accounts = [a for a in accounts if a.uin == uin]
    if not accounts:
        from . import discovery
        checked = discovery.discover_qq(root).summary()
        detail = f"已检查：{checked}。" if checked else ""
        raise SourceError("没有找到 QQ 数据目录（UserDataInfo.ini 与文档目录下都没有 "
                          "<QQ号>/nt_qq/nt_db/nt_msg.db）。" + detail)
    # Prefer the account with the largest history, then the most recently written.
    def rank(account: Account) -> tuple[int, float]:
        try:
            stat = account.db_path.stat()
            return stat.st_size, stat.st_mtime
        except OSError:
            return 0, 0.0
    return max(accounts, key=rank)


def saved_key_matches(account: Account, key: str) -> bool | None:
    """Check a saved key against ``nt_msg.db`` page 1.

    ``False`` means the key is demonstrably stale; ``None`` means the probe
    could not be read (locked/being written), so callers must not reject it.
    """
    try:
        with account.db_path.open("rb") as handle:
            raw = handle.read(HEADER_SIZE + PAGE_SIZE)
    except OSError:
        return None
    if len(raw) < HEADER_SIZE + PAGE_SIZE:
        return None
    return verify(raw, key) is not None


def load_profile(db: str | Path | None = None, key: str | None = None,
                 key_file: str | Path | None = None, root: str | Path | None = None,
                 uin: str | None = None) -> QQProfile:
    account = locate(db, root, uin)
    resolved = load_key(key, key_file, account.db_dir)
    state = saved_key_matches(account, resolved)
    if state is False:
        raise SourceError(
            "已保存的 QQ 密钥已失效，无法解开 nt_msg.db（可能已过期或 QQ 重新登录过）。"
            "请保持 QQ 运行，然后在页面点击「提取QQ密钥」重新提取。"
        )
    return QQProfile(account=account, key=resolved)


# ---------------------------------------------------------------- source ------

_C_LOCAL, _C_SERVER, _C_TS = "[40001]", "[40002]", "[40050]"
_C_SENDER, _C_PEER, _C_BLOB = "[40020]", "[40021]", "[40800]"
_C_NAME, _C_REMARK = "[40094]", "[40095]"


def _stable_read(path: Path) -> tuple[bytes, tuple[int, int]]:
    """Read the live DB until two stats agree and the payload is page-aligned."""
    data = b""
    last = None
    for _ in range(4):
        before = path.stat()
        data = path.read_bytes()
        after = path.stat()
        sig = (after.st_mtime_ns, len(data))
        aligned = len(data) > HEADER_SIZE and (len(data) - HEADER_SIZE) % PAGE_SIZE == 0
        if aligned and (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
            return data, sig
        last = sig
    if len(data) <= HEADER_SIZE or (len(data) - HEADER_SIZE) % PAGE_SIZE:
        raise SourceError("QQ 数据库正在写入，长度不完整，请稍后再试。")
    return data, last


class QQSource:
    """Auto-discovered QQ NT account exposing the WeChat ``Source`` interface."""

    label = "本机 QQ 数据库（已解密）"

    def __init__(self, profile: QQProfile):
        self.profile = profile
        self._lock = threading.Lock()
        self._plain: bytes | None = None
        self._sig: tuple[int, int] | None = None
        self._contacts: list[dict] | None = None
        self._self: str | None = None

    # -- decrypted snapshot (re-decrypt when the live DB changes) --
    def _plain_bytes(self) -> bytes:
        path = self.profile.db_path
        with self._lock:
            raw, sig = _stable_read(path)
            if self._plain is None or sig != self._sig:
                self._plain, _ = decrypt(raw, self.profile.key)
                self._sig = sig
                self._contacts = None
            return self._plain

    def _db(self) -> sqlite3.Connection:
        con = sqlite3.connect(":memory:")
        con.deserialize(self._plain_bytes())
        con.execute("PRAGMA query_only=ON")
        return con

    def _self_uid(self, con: sqlite3.Connection) -> str | None:
        if self._self is None:
            rows = con.execute(
                f"SELECT {_C_SENDER} FROM c2c_msg_table "
                f"WHERE {_C_SENDER} <> '' AND {_C_SENDER} <> {_C_PEER}"
            ).fetchall()
            counts: dict[str, int] = {}
            for (uid,) in rows:
                if uid:
                    counts[uid] = counts.get(uid, 0) + 1
            self._self = max(counts, key=counts.get) if counts else None
        return self._self

    # -- contacts --
    def contacts(self) -> list[dict]:
        if self._contacts is not None:
            return self._contacts
        con = self._db()
        try:
            me = self._self_uid(con)
            names: dict[str, tuple[str, str]] = {}
            try:
                for uid, name, remark in con.execute(
                        f"SELECT {_C_PEER}, {_C_NAME}, {_C_REMARK} FROM recent_contact_v3_table"):
                    if uid:
                        names[uid] = ((name or "").strip(), (remark or "").strip())
            except sqlite3.Error:
                pass
            stats: dict[str, list[int]] = {}
            for sender, peer, ts, blob in con.execute(
                    f"SELECT {_C_SENDER}, {_C_PEER}, {_C_TS}, {_C_BLOB} FROM c2c_msg_table"):
                if not peer or not ts or ts <= 0:
                    continue
                kind, text = message_text(blob)
                row = stats.setdefault(peer, [0, 0])
                row[0] += 1
                if text:
                    row[1] += 1
        finally:
            con.close()
        items = []
        for uid, (messages, texts) in stats.items():
            if uid == me or not texts:
                continue
            name, remark = names.get(uid, ("", ""))
            items.append({"wxid": uid, "uid": uid, "remark": remark, "nickname": name,
                          "label": remark or name or uid,
                          "messages": messages, "text": texts})
        items.sort(key=lambda item: -item["text"])
        self._contacts = items
        return items

    def find(self, query: str) -> dict:
        if not query:
            raise SourceError("请提供联系人的备注名、昵称或 QQ 号。")
        items = self.contacts()
        exact = [c for c in items if query == c["wxid"]]
        if exact:
            return exact[0]
        key = query.casefold()
        exact = [c for c in items if key in (c["label"].casefold(), c["nickname"].casefold())]
        matches = exact or [c for c in items if key in c["label"].casefold() or key in c["nickname"].casefold()]
        if not matches:
            raise SourceError(f"没有找到匹配“{query}”的联系人。")
        if len(matches) > 1:
            raise SourceError(f"“{query}”匹配多个联系人，请从下拉列表选择，或输入完整 QQ 号。")
        return matches[0]

    def conversation(self, query: str) -> Conversation:
        contact = self.find(query)
        con = self._db()
        try:
            me = self._self_uid(con)
            peer = contact["wxid"]
            rows = con.execute(
                f"SELECT {_C_LOCAL}, {_C_SERVER}, {_C_TS}, {_C_SENDER}, {_C_BLOB} "
                f"FROM c2c_msg_table WHERE {_C_PEER} = ? AND {_C_TS} > 0 "
                f"ORDER BY {_C_TS}, {_C_LOCAL}", (peer,)).fetchall()
        finally:
            con.close()
        records = []
        for local, server, ts, sender, blob in rows:
            if not sender:
                continue
            _, text = message_text(blob)
            records.append({"local": int(local), "server": int(server or 0), "ts": int(ts),
                            "sort": int(local), "account": sender,
                            "kind": 1 if text else 49, "body": text})
        if not records:
            raise SourceError(f"“{contact['label']}”在本机 QQ 记录中没有可分析的消息。")
        frame = pd.DataFrame.from_records(records)
        frame = frame.drop_duplicates("local").sort_values(["ts", "sort", "local"]).reset_index(drop=True)
        frame["dt"] = pd.to_datetime(frame.ts, unit="s", utc=True).dt.tz_convert(TZ)
        frame["sender"] = frame.account.map(lambda account: "我" if account == me else "对方")
        return Conversation(wxid=peer, remark=contact["remark"], nickname=contact["nickname"],
                            frame=frame, shards=["nt_msg.db/c2c_msg_table"], wal_pages=0)
