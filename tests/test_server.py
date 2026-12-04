import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from wechat_insight import words
from wechat_insight.server import serve


def test_tokens_drop_stopwords_and_single_chars():
    result = words.tokens('我们今天可以一起去图书馆复习')
    assert '我们' not in result
    assert '可以' not in result
    assert all(len(token) >= 2 for token in result)


def test_cloud_returns_png():
    if not words.font_path():
        pytest.skip('本机没有可用中文字体')
    import pandas as pd
    frame = pd.DataFrame({'kind': [1, 1], 'sender': ['我', '对方'], 'body': ['晚安宝宝', '晚安宝宝'],
                          'date': pd.to_datetime(['2026-11-01', '2026-11-02'])})
    data = words.cloud(frame)
    assert data[:8] == b'\x89PNG\r\n\x1a\n'


@pytest.fixture()
def server():
    httpd = serve(demo=True, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()
    httpd.server_close()


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.status, response.read()


def test_sections_and_setup(server):
    status, body = fetch(f'{server}/api/sections')
    payload = json.loads(body)
    assert status == 200
    assert len(payload['sections']) >= 8
    assert payload['default'] == [item['key'] for item in payload['sections']]
    status, body = fetch(f'{server}/api/setup')
    assert json.loads(body)['demo'] is True


def test_report_filters_sections():
    from wechat_insight import report
    assert report.normalise('overview,words') == ['overview', 'words']
    assert report.normalise('nope') == report.DEFAULT_SECTIONS
    assert report.normalise('') == report.DEFAULT_SECTIONS


def test_health(server):
    status, body = fetch(f'{server}/api/health')
    assert status == 200
    assert json.loads(body)['demo'] is True


def test_analysis_payload(server):
    contact = urllib.parse.quote('演示好友')
    status, body = fetch(f'{server}/api/analysis?contact={contact}')
    payload = json.loads(body)
    assert status == 200
    assert payload['meta']['messages'] > 0
    for key in ('daily', 'monthly', 'response', 'sessions', 'burstiness', 'circadian', 'language',
                'words', 'conclusions', 'notes'):
        assert key in payload
    assert payload['conclusions']['overview']


def test_unknown_contact_returns_error(server):
    contact = urllib.parse.quote('不存在的联系人')
    request = urllib.request.Request(f'{server}/api/analysis?contact={contact}')
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=30)
    assert error.value.code == 400
