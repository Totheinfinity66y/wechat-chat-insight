"""Discovery matrix: every directory layout we have seen or expect, simulated.

Each test builds a throw-away home / OneDrive / APPDATA tree and monkeypatches
the environment, so no real WeChat or QQ installation is touched.  The cases
mirror the field failures behind 0.2.11 and the plan's acceptance matrix.
"""
import hashlib
import hmac
import json
import logging
import os
import struct
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from wechat_insight import config, diagnostics, discovery, log, qq_source, server, wechat_key
from wechat_insight.server import Registry, serve
from wechat_insight.source import SourceError

PAGE = 4096


@pytest.fixture()
def box(tmp_path, monkeypatch):
    """Hermetic Windows-like environment: fake home, OneDrive, APPDATA, LOCALAPPDATA."""
    home = tmp_path / 'home'
    home.mkdir()
    onedrive = tmp_path / 'OneDrive'
    onedrive.mkdir()
    appdata = tmp_path / 'appdata'
    appdata.mkdir()
    local = tmp_path / 'localappdata'
    local.mkdir()
    monkeypatch.setenv('USERPROFILE', str(home))
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('APPDATA', str(appdata))
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    monkeypatch.setenv('OneDrive', str(onedrive))
    for name in ('OneDriveConsumer', 'OneDriveCommercial', 'WECHAT_INSIGHT_PROFILE',
                 'QQ_INSIGHT_KEY', 'QQ_INSIGHT_KEY_FILE', 'MYDOCS',
                 'CHATJOURNAL_LOG_DIR'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(discovery, 'known_documents_dir', lambda: None)
    monkeypatch.setattr(discovery, 'shell_personal_dir', lambda: None)
    monkeypatch.setattr(qq_source, '_INI', tmp_path / 'missing-UserDataInfo.ini')
    qq_source._INI_ERROR = None
    return SimpleNamespace(tmp_path=tmp_path, home=home, onedrive=onedrive,
                           appdata=appdata, local=local)


def _wechat_storage(path: Path, shard: str = 'message/message_0.db') -> Path:
    (path / shard).parent.mkdir(parents=True, exist_ok=True)
    (path / shard).write_bytes(b'\0' * 128)
    return path


def _qq_account(root: Path, uin: str = '10001', size: int = 4096) -> Path:
    db = root / uin / 'nt_qq' / 'nt_db'
    db.mkdir(parents=True)
    (db / 'nt_msg.db').write_bytes(b'\0' * size)
    return db / 'nt_msg.db'


def _page1(key: bytes, salt: bytes) -> bytes:
    page = bytearray((index * 7 + 3) % 256 for index in range(PAGE))
    page[:16] = salt
    mac_key = hashlib.pbkdf2_hmac('sha512', key, bytes(value ^ 0x3A for value in salt), 2, 32)
    tag = hmac.digest(mac_key, bytes(page[16:PAGE - 64]) + struct.pack('<I', 1), 'sha512')
    page[PAGE - 64:PAGE] = tag
    return bytes(page)


def _keyed_storage(tmp_path: Path, subdir: str = 'xwechat_files/acct/db_storage'):
    db = tmp_path / subdir
    key, salt = bytes([7]) * 32, bytes([9]) * 16
    (db / 'message').mkdir(parents=True)
    (db / 'message' / 'message_0.db').write_bytes(_page1(key, salt))
    return db, salt.hex(), key.hex()


# 1 ------------------------------------------------------------------ OneDrive root
def test_onedrive_root_xwechat_files_is_found(box, monkeypatch):
    storage = _wechat_storage(box.onedrive / 'xwechat_files' / 'wxid_a' / 'db_storage')
    report = discovery.discover_wechat()
    best = report.best(('wechat4',))
    assert best is not None and best.path == storage
    assert best.source in ('onedrive', 'scan')
    assert storage in config.wechat_data_dirs()


# 2 ------------------------------------------------- OneDrive localized "文档" QQ
def test_onedrive_localized_documents_qq(box, monkeypatch):
    root = box.onedrive / '文档' / 'Tencent Files'
    db = _qq_account(root)
    report = discovery.discover_qq()
    best = report.best(('qq',))
    assert best is not None and best.path == root
    assert '本地化目录' in ' '.join(report.hints)
    assert root in qq_source.data_roots()
    accounts = qq_source.find_accounts(root)
    assert accounts[0].db_path == db


# 3 ------------------------------------------------------- vendor ini MyDocument
def test_vendor_config_mydocument_is_used(box, monkeypatch):
    base = box.tmp_path / 'custom-docs'
    storage = _wechat_storage(base / 'xwechat_files' / 'wxid_v' / 'db_storage')
    ini = box.appdata / 'Tencent' / 'xwechat' / 'config' / 'abc123.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text('[General]\nMyDocument=' + str(base) + '\n', encoding='utf-8')
    report = discovery.discover_wechat()
    best = report.best(('wechat4',))
    assert best is not None and best.path == storage
    assert best.source == 'vendor-config' and best.confidence >= 90


# 4 ------------------------------------------------------------- %VAR% expansion
def test_vendor_config_expands_environment_variables(box, monkeypatch):
    base = box.tmp_path / 'var-docs'
    storage = _wechat_storage(base / 'xwechat_files' / 'wxid_env' / 'db_storage')
    monkeypatch.setenv('MYDOCS', str(base))
    ini = box.appdata / 'Tencent' / 'xwechat' / 'config' / 'vars.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text('[General]\nMyDocument=%MYDOCS%\n', encoding='utf-8')
    report = discovery.discover_wechat()
    assert report.best(('wechat4',)).path == storage


# 5 ------------------------------------------------------- encodings and corruption
def test_vendor_config_handles_bom_and_gb18030(box, monkeypatch):
    base = box.tmp_path / '中文目录'
    storage = _wechat_storage(base / 'xwechat_files' / 'wxid_bom' / 'db_storage')
    ini = box.appdata / 'Tencent' / 'xwechat' / 'config' / 'bom.ini'
    ini.parent.mkdir(parents=True)
    ini.write_bytes(('﻿[General]\nMyDocument=' + str(base)).encode('utf-8'))
    assert discovery.read_config_text(ini) is not None
    report = discovery.discover_wechat()
    assert report.best(('wechat4',)).path == storage

    qq_root = box.tmp_path / '腾讯文件' / 'Tencent Files'
    _qq_account(qq_root)
    qq_ini = box.tmp_path / 'UserDataInfo.ini'
    qq_ini.write_bytes(f'[UserDataSet]\nUserDataSavePath={qq_root}\n'.encode('gb18030'))
    monkeypatch.setattr(qq_source, '_INI', qq_ini)
    qq_report = discovery.discover_qq()
    assert qq_report.best(('qq',)).path == qq_root

    broken = box.appdata / 'Tencent' / 'xwechat' / 'config' / 'broken.ini'
    broken.write_bytes(b'\x80\x81\xff not an ini at all')
    assert discovery.read_config_text(broken) is not None  # lossy, never fatal
    # A broken vendor file must not stop other evidence from being probed.
    assert discovery.discover_wechat() is not None


# 6 ------------------------------------------------------------ WeChat 3.x layout
def test_wechat3_layout_is_recognised_and_explained(box, monkeypatch):
    msg = box.home / 'Documents' / 'WeChat Files' / 'wxid_old' / 'Msg'
    msg.mkdir(parents=True)
    (msg / 'Multi' / 'MSG0.db').parent.mkdir()
    (msg / 'Multi' / 'MSG0.db').write_bytes(b'\0' * 64)
    report = discovery.discover_wechat(home=box.home)
    best = report.best(('wechat3',))
    assert best is not None and best.path.name == 'wxid_old'
    assert any('3.x' in hint for hint in report.hints)
    with pytest.raises(SourceError, match='3.x'):
        wechat_key.extract_profile(db_dir=None, profile_dir=box.tmp_path / 'profile')


# 7 --------------------------------------------------------------- Store layout
def test_store_layout_candidate(box, monkeypatch):
    packages = (box.local / 'Packages'
                / 'TencentWeChatLimited.forWindows10_sdtnhv12zgd7a'
                / 'LocalCache' / 'Roaming' / 'Tencent' / 'WeChatAppStore'
                / 'WeChatAppStore Files')
    storage = _wechat_storage(packages / 'wxid_store' / 'db_storage')
    report = discovery.discover_wechat()
    store = [item for item in report.candidates if item.source == 'store']
    assert store and store[0].path == storage
    assert store[0].confidence == discovery.CONFIDENCE['store']


# 8 -------------------------------------------------------- multi-account ordering
def test_multiple_accounts_are_all_listed_and_ranked(box, monkeypatch):
    old = _wechat_storage(box.home / 'Documents' / 'xwechat_files' / 'wxid_old' / 'db_storage')
    new = _wechat_storage(box.home / 'Documents' / 'xwechat_files' / 'wxid_new' / 'db_storage')
    now = time.time()
    os.utime(old / 'message' / 'message_0.db', (now - 86400, now - 86400))
    os.utime(new / 'message' / 'message_0.db', (now, now))
    report = discovery.discover_wechat(home=box.home)
    ranked = [item.path for item in report.ranked(('wechat4',))]
    assert {old, new} <= set(ranked)
    assert ranked.index(new) < ranked.index(old)

    qq_root = box.home / 'Documents' / 'Tencent Files'
    _qq_account(qq_root, uin='10001', size=1024)
    _qq_account(qq_root, uin='20002', size=8192)
    accounts = qq_source.find_accounts(qq_root)
    assert {item.uin for item in accounts} == {'10001', '20002'}
    assert qq_source.locate(root=qq_root).uin == '20002'


# 9 ---------------------------------------------------- stale config.json db_dir
def test_stale_configured_db_dir_is_rediscovered(box, monkeypatch):
    db, salt, key_hex = _keyed_storage(box.home / 'Documents')
    profile = box.tmp_path / 'profile'
    profile.mkdir()
    (profile / 'config.json').write_text(
        json.dumps({'db_dir': str(box.tmp_path / 'gone')}), encoding='utf-8')
    (profile / 'all_keys.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(wechat_key, 'scan_runtime',
                        lambda db_files, target_salts, log=None: {salt: key_hex})
    summary = wechat_key.extract_profile(profile_dir=profile)
    assert Path(summary['db_dir']) == db
    saved = json.loads((profile / 'config.json').read_text(encoding='utf-8'))
    assert Path(saved['db_dir']) == db


# 10 ------------------------------------------------------------- permission error
def test_open_process_denied_is_reported_as_permission(box, monkeypatch):
    db, _salt, _key_hex = _keyed_storage(box.tmp_path)
    db_files = wechat_key.collect_db_files(db)
    monkeypatch.setattr(wechat_key, 'weixin_pids', lambda: [(4242, 0)])
    monkeypatch.setattr(wechat_key, 'wechat3_pids', lambda: [])
    monkeypatch.setattr(wechat_key, '_kernel32',
                        lambda: SimpleNamespace(OpenProcess=lambda *a: 0,
                                                CloseHandle=lambda *a: 1))
    with pytest.raises(SourceError, match='权限'):
        wechat_key.scan_runtime(db_files, {item['salt'] for item in db_files})


# 11 ------------------------------------------------------- explicit db_storage
def test_explicit_db_storage_is_accepted(box, monkeypatch):
    db, salt, key_hex = _keyed_storage(box.tmp_path)
    info = config.discover(explicit=db)
    assert info['found'] is False
    assert info['data_dir'] == str(db)
    assert info['state'] == 'no_key'
    assert '提取微信密钥' in info['message']
    assert info['candidates'] and info['candidates'][0]['path'] == str(db)

    monkeypatch.setattr(wechat_key, 'scan_runtime',
                        lambda db_files, target_salts, log=None: {salt: key_hex})
    summary = wechat_key.extract_profile(db_dir=db, profile_dir=box.tmp_path / 'profile')
    assert summary['verified'] == 1


# 12 --------------------------------------------------- only QQ available -> QQ
def test_default_source_is_qq_when_only_qq_is_ready(box, monkeypatch):
    account = qq_source.Account(uin='10001', db_dir=box.tmp_path / 'nt_db')
    account.db_dir.mkdir(parents=True)
    profile = qq_source.QQProfile(account=account, key='secret')
    registry = Registry(demo=False, profile=str(box.tmp_path / 'missing-wechat'),
                        qq_profile=profile, qq_options={'db': None, 'key_file': None, 'uin': None})
    info = registry.setup(None)
    assert info['default'] == 'qq'
    wechat = [item for item in info['sources'] if item['key'] == 'wechat'][0]
    qq = [item for item in info['sources'] if item['key'] == 'qq'][0]
    assert wechat['found'] is False and wechat['state'] == 'no_data'
    assert qq['found'] is True and qq['state'] == 'ok'


# ---------------------------------------------------------------- diagnostics --
def _reset_logging():
    logger = logging.getLogger(log.LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger._chat_journal_configured = False


def test_diagnostics_bundle_redacts_home_and_never_contains_keys(tmp_path, monkeypatch):
    _reset_logging()
    db, salt, key_hex = _keyed_storage(tmp_path)
    profile = tmp_path / 'home' / '.wechat-cli'
    profile.mkdir(parents=True)
    (profile / 'config.json').write_text(json.dumps({'db_dir': str(db)}), encoding='utf-8')
    (profile / 'all_keys.json').write_text(json.dumps({
        'message\\message_0.db': {'enc_key': key_hex, 'salt': salt, 'size_mb': 0.1},
    }), encoding='utf-8')
    home = tmp_path / 'home'
    monkeypatch.setenv('USERPROFILE', str(home))
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setattr(discovery, 'known_documents_dir', lambda: None)
    monkeypatch.setattr(discovery, 'shell_personal_dir', lambda: None)
    payload = diagnostics.collect_diagnostics(home=home)
    text = json.dumps(payload, ensure_ascii=False)
    assert payload['format'] == 'chat-journal-diagnostics-v1'
    assert payload['app']['version'] == '0.2.11'
    assert str(home) not in text
    assert key_hex not in text
    assert '%USERPROFILE%' in text
    entry = payload['profiles'][0]
    assert entry['key_entries'] == 1
    assert entry['key_files'] == ['message\\message_0.db']
    assert 'enc_key' not in text


def test_diagnostics_endpoint_and_download(tmp_path, monkeypatch):
    httpd = serve(profile=str(tmp_path / 'missing'), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        with urllib.request.urlopen(base + '/api/diagnostics', timeout=60) as response:
            payload = json.load(response)
        assert payload['format'] == 'chat-journal-diagnostics-v1'
        assert 'discovery' in payload and 'wechat' in payload['discovery']
        with urllib.request.urlopen(base + '/api/diagnostics?download=1', timeout=60) as response:
            assert response.headers['Content-Disposition'].startswith('attachment;')
            assert response.headers['Content-Type'].startswith('application/json')
            body = json.load(response)
        assert body['format'] == payload['format']
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_log_records_discovery_and_diagnostics_includes_it(tmp_path, monkeypatch, box):
    _reset_logging()
    monkeypatch.setenv('CHATJOURNAL_LOG_DIR', str(tmp_path / 'logs'))
    registry = Registry(demo=False, profile=str(tmp_path / 'missing'))
    try:
        registry.setup(None)
        text = (tmp_path / 'logs' / 'chat-journal.log').read_text(encoding='utf-8')
        assert 'discovery' in text
        assert 'wechat=' in text
    finally:
        _reset_logging()
