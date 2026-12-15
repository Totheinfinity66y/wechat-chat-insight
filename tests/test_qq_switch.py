import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from wechat_insight import config, qq_key, qq_source
from wechat_insight.server import Registry, serve
from wechat_insight.source import SourceError


def _get(base, path):
    with urllib.request.urlopen(base + path, timeout=30) as response:
        return response.status, json.load(response)


def test_qq_extract_key_uses_threads_and_returns_verified(tmp_path, monkeypatch):
    secret = 'qq-secret-key'
    account = qq_source.Account(uin='10001', db_dir=tmp_path / 'nt_db')
    account.db_dir.mkdir(parents=True)
    monkeypatch.setattr(qq_source, 'locate', lambda *args, **kwargs: account)
    monkeypatch.setattr(qq_key, '_page1', lambda path: b'P' * qq_source.PAGE_SIZE)
    monkeypatch.setattr(qq_key, 'qq_pids', lambda: [123])
    monkeypatch.setattr(qq_key, '_collect',
                        lambda pid: ({secret.encode(), b'wrong-key'}, True))

    def fake_verify(raw, text):
        assert raw[:qq_source.HEADER_SIZE] == b'\x00' * qq_source.HEADER_SIZE
        return text == secret

    monkeypatch.setattr(qq_source, 'verify', fake_verify)
    logs = []
    assert qq_key.extract_key(account.db_path, workers=2, log=logs.append) == secret
    assert logs
    assert all(secret not in message for message in logs)


def test_qq_key_http_endpoint_saves_and_refreshes_source(tmp_path, monkeypatch, capsys):
    secret = 'super-secret-qq-key-value'
    account = qq_source.Account(uin='10001', db_dir=tmp_path / 'nt_db')
    account.db_dir.mkdir(parents=True)
    key_file = tmp_path / 'home' / '.qq-insight' / 'key.txt'
    calls = []

    def fail_load(**options):
        raise SourceError('未找到 QQ 数据库密钥。')

    def fake_extract(db_path, *, verify_with=None, workers=16, log=print):
        calls.append((Path(db_path), verify_with))
        log('扫描 1 个 QQ 进程的可写内存…')
        return secret

    def fake_save(key):
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(key, encoding='utf-8')
        return key_file

    monkeypatch.setattr(qq_source, 'load_profile', fail_load)
    monkeypatch.setattr(qq_source, 'locate', lambda *args, **kwargs: account)
    monkeypatch.setattr(qq_key, 'extract_key', fake_extract)
    monkeypatch.setattr(qq_key, 'save_key', fake_save)

    httpd = serve(profile=str(tmp_path / 'wechat-missing'),
                  qq_key_file=str(tmp_path / 'no-such-key.txt'), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        _, before = _get(base, '/api/setup')
        qq_before = [item for item in before['sources'] if item['key'] == 'qq'][0]
        assert qq_before['found'] is False

        request = urllib.request.Request(base + '/api/qq-key', method='POST')
        with urllib.request.urlopen(request, timeout=30) as response:
            assert response.status == 200
            body = response.read().decode('utf-8')
        result = json.loads(body)
        assert result['found'] is True
        assert '已从 QQ 提取并保存数据库密钥' in result['message']
        assert secret not in body
        captured = capsys.readouterr()
        assert secret not in captured.out + captured.err
        assert key_file.read_text(encoding='utf-8') == secret
        assert calls == [(account.db_path, None)]

        _, after = _get(base, '/api/setup')
        qq_after = [item for item in after['sources'] if item['key'] == 'qq'][0]
        assert qq_after['found'] is True
        _, contacts = _get(base, '/api/setup')
        assert contacts['sources'][1]['key'] == 'qq'
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_qq_key_http_endpoint_rejects_demo():
    httpd = serve(demo=True, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        request = urllib.request.Request(base + '/api/qq-key', method='POST')
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request, timeout=30)
        assert error.value.code == 400
        assert '演示模式' in json.loads(error.value.read())['error']
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_setup_reloads_qq_when_key_appears(tmp_path, monkeypatch):
    account = qq_source.Account(uin='10001', db_dir=tmp_path / 'nt_db')
    account.db_dir.mkdir(parents=True)
    profile = qq_source.QQProfile(account=account, key='secret-key')
    state = {'ready': False}

    def load_profile(**options):
        if not state['ready']:
            raise SourceError('未找到 QQ 数据库密钥。')
        return profile

    monkeypatch.setattr(qq_source, 'load_profile', load_profile)
    registry = Registry(demo=False, profile=str(tmp_path / 'wechat-missing'),
                        qq_options={'db': None, 'key_file': None, 'uin': None})
    first = registry.setup(None)
    assert [item for item in first['sources'] if item['key'] == 'qq'][0]['found'] is False
    state['ready'] = True
    second = registry.setup(None)
    qq = [item for item in second['sources'] if item['key'] == 'qq'][0]
    assert qq['found'] is True
    assert registry.state('qq', None).source is not None


def test_windows_root_reads_gb18030_ini(tmp_path, monkeypatch):
    data_dir = tmp_path / '腾讯文件' / 'Tencent Files'
    ini = tmp_path / 'UserDataInfo.ini'
    ini.write_bytes(f'[UserDataSet]\nUserDataSavePath={data_dir}\n'.encode('gb18030'))
    monkeypatch.setattr(qq_source, '_INI', ini)
    assert qq_source._windows_root() == data_dir


def test_windows_root_reads_utf8_bom_ini(tmp_path, monkeypatch):
    data_dir = tmp_path / 'QQ目录'
    ini = tmp_path / 'UserDataInfo.ini'
    ini.write_bytes(('\ufeff[UserDataSet]\nUserDataSavePath=' + str(data_dir)).encode('utf-8'))
    monkeypatch.setattr(qq_source, '_INI', ini)
    assert qq_source._windows_root() == data_dir / 'Tencent Files'


def test_windows_root_survives_unreadable_ini(tmp_path, monkeypatch):
    ini = tmp_path / 'UserDataInfo.ini'
    ini.write_bytes(b'\x80\x81\xff not an ini')
    monkeypatch.setattr(qq_source, '_INI', ini)
    assert qq_source._windows_root() is None


def test_qq_ini_accepts_gb18030(tmp_path, monkeypatch):
    ini = tmp_path / 'UserDataInfo.ini'
    text = (
        '[UserDataSet]\r\n'
        'UserDataSavePathType=1\r\n'
        r'UserDataSavePath=C:\Users\徐\Documents\Tencent Files' '\r\n'
    )
    ini.write_bytes(text.encode('gb18030'))
    monkeypatch.setattr(qq_source, '_INI', ini)
    assert qq_source._windows_root() == Path(r'C:\Users\徐\Documents\Tencent Files')


def test_qq_data_roots_include_onedrive_localized_documents(tmp_path, monkeypatch):
    target = tmp_path / 'OneDrive' / '文档' / 'Tencent Files'
    target.mkdir(parents=True)
    monkeypatch.setattr(qq_source, '_windows_root', lambda: tmp_path / 'wrong')
    monkeypatch.setattr(config, '_documents_dir', lambda: None)
    monkeypatch.setenv('OneDrive', str(tmp_path / 'OneDrive'))
    monkeypatch.delenv('OneDriveConsumer', raising=False)
    monkeypatch.delenv('OneDriveCommercial', raising=False)
    assert target in qq_source.data_roots()


def test_qq_load_profile_rejects_stale_saved_key(tmp_path, monkeypatch):
    account = qq_source.Account(uin='10001', db_dir=tmp_path / 'nt_db')
    account.db_dir.mkdir(parents=True)
    account.db_path.write_bytes(b'\x00' * (qq_source.HEADER_SIZE + qq_source.PAGE_SIZE))
    monkeypatch.setattr(qq_source, 'locate', lambda *args, **kwargs: account)
    monkeypatch.setattr(qq_source, 'load_key', lambda *args, **kwargs: 'stale-key')
    with pytest.raises(SourceError, match='密钥已失效'):
        qq_source.load_profile(db=account.db_path)


def test_qq_extract_key_tries_16_byte_candidates_first(tmp_path, monkeypatch):
    secret = b'0123456789abcdef'
    account = qq_source.Account(uin='10001', db_dir=tmp_path / 'nt_db')
    account.db_dir.mkdir(parents=True)
    monkeypatch.setattr(qq_source, 'locate', lambda *args, **kwargs: account)
    monkeypatch.setattr(qq_key, '_page1', lambda path: b'P' * qq_source.PAGE_SIZE)
    monkeypatch.setattr(qq_key, 'qq_pids', lambda: [123])
    monkeypatch.setattr(qq_key, '_collect',
                        lambda pid: ({secret, b'A' * 128, b'B' * 32}, True))
    checked = []

    def fake_verify(raw, text):
        checked.append(len(text))
        return text == secret.decode()

    monkeypatch.setattr(qq_source, 'verify', fake_verify)
    assert qq_key.extract_key(account.db_path, workers=1) == secret.decode()
    assert checked[0] == 16
    assert checked == [16]
