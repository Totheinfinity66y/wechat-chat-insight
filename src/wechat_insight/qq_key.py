"""Extract the 16-byte QQ NT SQLCipher passphrase from a running QQ.exe process.

Read-only: enumerates QQ processes with Toolhelp32, walks committed writable memory
with VirtualQueryEx/ReadProcessMemory, treats every printable run (and UTF-16 run) as
a candidate passphrase, and keeps the one whose page-1 HMAC verifies against
``settings.db`` / ``nt_msg.db``.  Nothing is injected or modified.

Run once after logging in:  python -m wechat_insight qq-key
"""
from __future__ import annotations

import ctypes
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import qq_source

_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
_QW, _VM_READ = 0x0400, 0x0010
_TH32 = 0x00000002
_COMMIT, _GUARD = 0x1000, 0x100
_WRIT = {0x04, 0x08, 0x40, 0x80}
_CHUNK = 16 * 1024 * 1024
_OVERLAP = 0x2000
_MAX_REGION = 512 * 1024 * 1024
_RUN = re.compile(rb"[\x21-\x7e]{8,128}")
_U16 = re.compile(rb"(?:[\x21-\x7e]\x00){8,64}")


class _PROCESSENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32),
                ("th32ProcessID", ctypes.c_uint32), ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", ctypes.c_uint32), ("cntThreads", ctypes.c_uint32),
                ("th32ParentProcessID", ctypes.c_uint32), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_char * 260)]


class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_ulonglong), ("AllocationBase", ctypes.c_ulonglong),
                ("AllocationProtect", ctypes.c_uint32), ("__a1", ctypes.c_uint32),
                ("RegionSize", ctypes.c_ulonglong), ("State", ctypes.c_uint32),
                ("Protect", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("__a2", ctypes.c_uint32)]


def qq_pids() -> list[int]:
    snap = _k32.CreateToolhelp32Snapshot(_TH32, 0)
    if snap in (0, ctypes.c_void_p(-1).value):
        return []
    entry = _PROCESSENTRY32(); entry.dwSize = ctypes.sizeof(_PROCESSENTRY32)
    pids: list[int] = []
    try:
        ok = _k32.Process32First(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.decode("mbcs", "ignore").lower() == "qq.exe":
                pids.append(entry.th32ProcessID)
            ok = _k32.Process32Next(snap, ctypes.byref(entry))
    finally:
        _k32.CloseHandle(snap)
    return pids


def _collect(pid: int) -> tuple[set[bytes], bool]:
    handle = _k32.OpenProcess(_QW | _VM_READ, False, pid)
    if not handle:
        return set(), False
    cands: set[bytes] = set()
    read_any = False
    mbi = _MBI(); addr = 0
    try:
        while _k32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi),
                                  ctypes.sizeof(mbi)) == ctypes.sizeof(mbi):
            base, size, state, protect = mbi.BaseAddress, mbi.RegionSize, mbi.State, mbi.Protect
            if (state == _COMMIT and (protect & 0xFF) in _WRIT and not (protect & _GUARD)
                    and 0 < size <= _MAX_REGION):
                off = 0
                while off < size:
                    take = min(_CHUNK, size - off)
                    buf = ctypes.create_string_buffer(take); got = ctypes.c_size_t(0)
                    if _k32.ReadProcessMemory(handle, ctypes.c_void_p(base + off), buf,
                                              ctypes.c_size_t(take), ctypes.byref(got)) and got.value:
                        data = buf.raw[:got.value]
                        read_any = True
                        cands.update(_RUN.findall(data))
                        cands.update(m.group()[::2] for m in _U16.finditer(data))
                    if take <= _OVERLAP:
                        break
                    off += take - _OVERLAP
            addr = base + size
            if addr <= base:
                break
    finally:
        _k32.CloseHandle(handle)
    return cands, read_any


_RAW = b""


def _init(page1: bytes) -> None:
    # verify() slices off HEADER_SIZE bytes, so prepend a zeroed header to the page.
    global _RAW
    _RAW = b"\x00" * qq_source.HEADER_SIZE + page1


def _check(pw: bytes) -> bytes | None:
    if not pw or len(pw) > 4096:
        return None
    try:
        text = pw.decode("latin-1")
    except Exception:
        return None
    return pw if qq_source.verify(_RAW, text) else None


def _page1(path: Path) -> bytes | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) < qq_source.HEADER_SIZE + qq_source.PAGE_SIZE:
        return None
    return raw[qq_source.HEADER_SIZE:qq_source.HEADER_SIZE + qq_source.PAGE_SIZE]


def extract_key(db_path: str | Path, *, verify_with: str | Path | None = None,
                workers: int = 16, log=print) -> str:
    """Scan QQ processes and return the passphrase that verifies against the given DB."""
    account = qq_source.locate(db_path)
    # The page-1 prefix used by verify() must be bytes *after* the 1024-byte header.
    probe = Path(verify_with) if verify_with else account.db_dir / "settings.db"
    page1 = _page1(probe)
    if page1 is None:
        page1 = _page1(account.db_path)
    if page1 is None:
        raise qq_source.SourceError("找不到可用于校验的 settings.db / nt_msg.db。")

    pids = qq_pids()
    if not pids:
        raise qq_source.SourceError("没有发现运行中的 QQ.exe；请先登录 QQ 再提取密钥。")
    log(f"扫描 {len(pids)} 个 QQ 进程的可写内存…")
    started = time.time()
    candidates: set[bytes] = set()
    for pid in pids:
        found, read_any = _collect(pid)
        candidates |= found
        if read_any:
            log(f"  pid {pid}: 累计候选 {len(candidates)}")
    candidates = {c for c in candidates if 8 <= len(c) <= 128}
    log(f"共 {len(candidates)} 个候选，开始校验（{time.time() - started:.0f}s）…")

    _init(page1)
    # QQ NT uses a 16-byte passphrase. Check that small subset first instead
    # of making a user wait for hundreds of thousands of long printable runs.
    preferred = [candidate for candidate in candidates if len(candidate) == 16]
    remaining = [candidate for candidate in candidates if len(candidate) != 16]
    for batch in (preferred, remaining):
        if not batch:
            continue
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(_check, batch):
                if result:
                    return result.decode("latin-1")
    raise qq_source.SourceError("没有在 QQ 进程内存中找到可用密钥（可能未登录或版本不匹配）。")


def save_key(key: str) -> Path:
    path = Path.home() / ".qq-insight" / "key.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(key, encoding="utf-8")
    return path
