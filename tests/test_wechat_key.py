import hashlib
import hmac
import json
import struct
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

import pytest

from wechat_insight import cli, config, wechat_key
from wechat_insight.config import load_profile
from wechat_insight.server import serve
from wechat_insight.source import SourceError

PAGE = 4096
KEY = bytes(range(32))


def _page1(key: bytes, salt: bytes) -> bytes:
    page = bytearray((index * 7 + 3) % 256 for index in range(PAGE))
    page[:16] = salt
    mac_key = hashlib.pbkdf2_hmac('sha512', key, bytes(value ^ 0x3A for value in salt), 2, 32)
    tag = hmac.digest(mac_key, bytes(page[16:PAGE - 64]) + struct.pack('<I', 1), 'sha512')
    page[PAGE - 64:PAGE] = tag
    return bytes(page)


def _write_db(path: Path, key: bytes, salt: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_page1(key, salt))


def _fixture(tmp_path: Path):
    db_dir = tmp_path / 'xwechat_files' / 'account' / 'db_storage'
    key_contact, salt_contact = bytes([1]) * 32, bytes([11]) * 16
    key_message, salt_message = bytes([2]) * 32, bytes([22]) * 16
    _write_db(db_dir / 'contact' / 'contact.db', key_contact, salt_contact)
    _write_db(db_dir / 'message' / 'message_0.db', key_message, salt_message)
    keys = {
        salt_contact.hex(): key_contact.hex(),
        salt_message.hex(): key_message.hex(),
    }
    return db_dir, keys, {key_contact.hex(), key_message.hex()}


def test_verify_page1_accepts_only_matching_key():
    page = _page1(KEY, b'salt-0123456789x')
    assert wechat_key.verify_page1(KEY, page) is True
    wrong = bytearray(KEY)
    wrong[0] ^= 1
    assert wechat_key.verify_page1(bytes(wrong), page) is False
    assert wechat_key.verify_page1(KEY, page[:100]) is False


def test_data_dir_discovery_finds_xwechat_account(tmp_path):
    db = tmp_path / 'Documents' / 'xwechat_files' / 'wxid_demo_abcd' / 'db_storage'
    (db / 'message').mkdir(parents=True)
    (db / 'message' / 'message_0.db').write_bytes(b'x')
    found = config.wechat_data_dirs(tmp_path)
    assert found == [db]


def test_extract_profile_writes_verified_keys_without_logging_them(tmp_path, monkeypatch, capsys):
    db_dir, keys, all_keys = _fixture(tmp_path)
    profile_dir = tmp_path / 'profile'
    logs: list[str] = []

    def fake_scan(db_files, target_salts, log=None):
        assert len(db_files) == 2
        assert target_salts == set(keys)
        if log:
            log('扫描完成：匹配 2/2 个密钥。')
        return dict(keys)

    monkeypatch.setattr(wechat_key, 'scan_runtime', fake_scan)
    summary = wechat_key.extract_profile(db_dir=db_dir, profile_dir=profile_dir,
                                         log=logs.append)
    assert summary['total'] == 2
    assert summary['extracted'] == 2
    assert summary['verified'] == 2
    assert summary['unresolved'] == []
    assert '已从微信提取并保存 2 个密钥' in summary['message']
    text = json.dumps(summary, ensure_ascii=False) + ''.join(logs)
    assert all(key not in text for key in all_keys)
    profile = load_profile(profile_dir)
    assert profile.db_dir == db_dir
    assert set(profile.keys) == {'contact\\contact.db', 'message\\message_0.db'}
    assert {record['enc_key'] for record in profile.keys.values()} == all_keys

    assert cli.main(['--profile', str(profile_dir), 'wechat-key',
                     '--db-dir', str(db_dir)]) == 0
    captured = capsys.readouterr()
    assert '密钥已是最新' in captured.out
    assert all(key not in captured.out + captured.err for key in all_keys)


def test_extract_profile_skips_scan_when_keys_are_valid(tmp_path, monkeypatch):
    db_dir, keys, _ = _fixture(tmp_path)
    profile_dir = tmp_path / 'profile'
    monkeypatch.setattr(wechat_key, 'scan_runtime', lambda *a, **k: dict(keys))
    wechat_key.extract_profile(db_dir=db_dir, profile_dir=profile_dir)

    def fail_scan(*args, **kwargs):
        raise AssertionError('valid keys should not trigger a process scan')

    monkeypatch.setattr(wechat_key, 'scan_runtime', fail_scan)
    summary = wechat_key.extract_profile(db_dir=db_dir, profile_dir=profile_dir)
    assert summary['extracted'] == 0
    assert summary['already_valid'] == 2
    assert '密钥已是最新' in summary['message']


def test_extract_profile_backs_up_and_replaces_stale_keys(tmp_path, monkeypatch):
    db_dir, keys, _ = _fixture(tmp_path)
    profile_dir = tmp_path / 'profile'
    profile_dir.mkdir()
    stale = {
        'contact\\contact.db': {'enc_key': '00' * 32, 'salt': bytes([11]).hex() * 16, 'size_mb': 0.1},
        'message\\message_0.db': {'enc_key': '11' * 32, 'salt': bytes([22]).hex() * 16, 'size_mb': 0.1},
    }
    (profile_dir / 'all_keys.json').write_text(json.dumps(stale), encoding='utf-8')
    (profile_dir / 'config.json').write_text(json.dumps({'db_dir': str(db_dir)}), encoding='utf-8')
    monkeypatch.setattr(wechat_key, 'scan_runtime', lambda *a, **k: dict(keys))

    summary = wechat_key.extract_profile(db_dir=db_dir, profile_dir=profile_dir)
    assert summary['extracted'] == 2
    assert summary['verified'] == 2
    assert len(summary['backups']) == 1
    backup = profile_dir / summary['backups'][0]
    assert json.loads(backup.read_text(encoding='utf-8')) == stale
    profile = load_profile(profile_dir)
    pages = {item['salt']: item['page1'] for item in wechat_key.collect_db_files(db_dir)}
    assert set(profile.keys) == {'contact\\contact.db', 'message\\message_0.db'}
    for record in profile.keys.values():
        assert wechat_key.verify_page1(bytes.fromhex(record['enc_key']), pages[record['salt']])


def test_extract_profile_reports_missing_data_and_wechat(tmp_path, monkeypatch):
    with pytest.raises(SourceError, match='没有找到微信数据目录'):
        wechat_key.extract_profile(db_dir=tmp_path / 'nope', profile_dir=tmp_path / 'profile')

    db_dir, keys, _ = _fixture(tmp_path)
    monkeypatch.setattr(wechat_key, 'weixin_pids', lambda: [])
    with pytest.raises(SourceError, match='没有发现运行中的微信'):
        wechat_key.extract_profile(db_dir=db_dir, profile_dir=tmp_path / 'profile2')


def test_wechat_key_http_endpoint(tmp_path, monkeypatch):
    summary = {'profile': str(tmp_path / 'profile'), 'db_dir': str(tmp_path / 'db'),
               'total': 3, 'verified': 3, 'already_valid': 0, 'extracted': 3,
               'unresolved': [], 'backups': [], 'message': '已从微信提取并保存 3 个密钥，共验证 3/3 个数据库。'}
    calls = []

    def fake_extract(profile_dir=None, db_dir=None, log=None):
        calls.append(profile_dir)
        return summary

    monkeypatch.setattr(wechat_key, 'extract_profile', fake_extract)
    httpd = serve(profile=str(tmp_path / 'profile'), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        req = urllib.request.Request(base + '/api/wechat-key', method='POST')
        with urllib.request.urlopen(req, timeout=30) as response:
            assert response.status == 200
            assert json.load(response) == summary
        assert calls == [str(tmp_path / 'profile')]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_wechat_key_http_endpoint_accepts_data_dir_as_profile(tmp_path, monkeypatch):
    db_dir, _, _ = _fixture(tmp_path)
    records = []

    def fake_extract(profile_dir=None, db_dir=None, log=None):
        records.append((profile_dir, db_dir))
        return {'profile': str(tmp_path / 'profile'), 'db_dir': str(db_dir),
                'total': 2, 'verified': 2, 'already_valid': 0, 'extracted': 2,
                'unresolved': [], 'backups': [], 'message': 'ok'}

    monkeypatch.setattr(wechat_key, 'extract_profile', fake_extract)
    httpd = serve(profile=str(tmp_path / 'profile'), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        req = urllib.request.Request(
            base + '/api/wechat-key?profile=' + quote(str(db_dir)), method='POST')
        with urllib.request.urlopen(req, timeout=30) as response:
            assert response.status == 200
        assert records == [(None, str(db_dir))]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_wechat_key_http_endpoint_rejects_demo():
    httpd = serve(demo=True, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        req = urllib.request.Request(base + '/api/wechat-key', method='POST')
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(req, timeout=30)
        assert error.value.code == 400
        assert '演示模式' in json.loads(error.value.read())['error']
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_data_dir_discovery_finds_xwechat_under_onedrive_root(tmp_path, monkeypatch):
    onedrive = tmp_path / 'OneDrive'
    db = onedrive / 'xwechat_files' / 'wxid_onedrive' / 'db_storage'
    (db / 'message').mkdir(parents=True)
    (db / 'message' / 'message_0.db').write_bytes(b'x')
    monkeypatch.setenv('OneDrive', str(onedrive))
    monkeypatch.delenv('OneDriveConsumer', raising=False)
    monkeypatch.delenv('OneDriveCommercial', raising=False)
    monkeypatch.setattr(config, '_documents_dir', lambda: tmp_path / 'redirected-docs')
    assert db in config.wechat_data_dirs()
