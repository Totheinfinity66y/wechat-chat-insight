import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from wechat_insight import config, report, words
from wechat_insight.source import Source, SourceError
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
    with urllib.request.urlopen(url, timeout=90) as response:
        return response.status, response.read()


def test_sections_and_setup(server):
    status, body = fetch(f'{server}/api/sections')
    payload = json.loads(body)
    assert status == 200
    assert len(payload['sections']) >= 8
    assert payload['default'] == ['story']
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
                'words', 'conclusions', 'notes', 'story', 'rhythm'):
        assert key in payload
    assert payload['conclusions']['overview']
    assert payload['conclusions']['story']
    assert payload['story']
    assert all({'kicker', 'title', 'value', 'hint', 'basis'} <= set(item) for item in payload['story'])
    assert payload['rhythm']['gaps'] > 0
    assert payload['daily'][0]['ma7_n'] == 1
    assert isinstance(payload['monthly'][0]['partial'], bool)
    assert payload['circadian']['heat'][0]['days'] > 0


def test_theme_payload_fields(server):
    contact = urllib.parse.quote('演示好友')
    _, body = fetch(f'{server}/api/analysis?demo=1&contact={contact}')
    payload = json.loads(body)
    assert 'ma7_n' in payload['daily'][0]
    assert 'partial' in payload['monthly'][0]
    assert 'days' in payload['circadian']['heat'][0]


def test_unknown_contact_returns_error(server):
    contact = urllib.parse.quote('不存在的联系人')
    request = urllib.request.Request(f'{server}/api/analysis?contact={contact}')
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=30)
    assert error.value.code == 400


def test_missing_profile_allows_startup_and_demo(tmp_path):
    httpd = serve(profile=str(tmp_path / 'missing'), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        assert fetch(base + '/')[0] == 200
        assert json.loads(fetch(base + '/api/setup')[1])['found'] is False
        assert json.loads(fetch(base + '/api/setup?demo=1')[1])['demo'] is True
        assert json.loads(fetch(base + '/api/contacts?demo=1')[1])['contacts'][0]['wxid'] == 'demo_contact'
        assert json.loads(fetch(base + '/api/health')[1])['demo'] is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_explicit_profile_does_not_fall_back(tmp_path, monkeypatch):
    (tmp_path / 'config.json').write_text(json.dumps({'db_dir': str(tmp_path)}), encoding='utf-8')
    (tmp_path / 'all_keys.json').write_text('{}', encoding='utf-8')
    monkeypatch.setenv(config.PROFILE_ENV, str(tmp_path))
    assert config.discover()['found'] is True
    assert config.discover(tmp_path / 'typo')['found'] is False
    (tmp_path / 'config.json').write_text('{}', encoding='utf-8')
    assert config.discover(tmp_path)['found'] is False


def test_analysis_cloud_uses_the_same_filters(server):
    query = urllib.parse.urlencode({'contact': 'demo_contact', 'start': '2020-01-01', 'end': '2030-12-31'})
    _, body = fetch(f'{server}/api/analysis?{query}')
    cloud = json.loads(body)['clouds']['全部']
    assert urllib.parse.parse_qs(urllib.parse.urlparse(cloud).query) == {
        'contact': ['demo_contact'], 'start': ['2020-01-01'], 'end': ['2030-12-31'], 'demo': ['1'],
    }
    if words.font_path():
        assert fetch(server + cloud)[1].startswith(b'\x89PNG\r\n\x1a\n')


def test_duplicate_contacts_require_an_id(monkeypatch):
    contacts = [
        {'wxid': 'wxid_1', 'label': '同名', 'nickname': '同名'},
        {'wxid': 'wxid_2', 'label': '同名', 'nickname': '同名'},
    ]
    source = Source.__new__(Source)
    monkeypatch.setattr(source, 'contacts', lambda: contacts)
    with pytest.raises(SourceError, match='匹配多个'):
        source.find('同名')
    assert source.find('wxid_2') == contacts[1]


def test_report_wordcloud_only_when_selected_and_available(monkeypatch):
    def unavailable(frame):
        calls.append(frame)
        raise ValueError('no usable font')

    calls = []
    monkeypatch.setattr(words, 'cloud', unavailable)
    frame = object()
    bundle = {'frame': frame, 'words': {'top': [{'word': '测试'}]}}
    assert 'window.__INSIGHT__=' in report.build_html(bundle, ['overview'])
    assert calls == []
    assert 'window.__INSIGHT__=' in report.build_html(bundle, ['words'])
    assert calls == [frame]
    bundle['words']['top'] = []
    assert 'window.__INSIGHT__=' in report.build_html(bundle, ['words'])
    assert calls == [frame]


def test_prepared_report_can_preview_and_retry_download(server):
    params = urllib.parse.urlencode({'contact': 'demo_contact', 'sections': 'summary'})
    _, body = fetch(f'{server}/api/report/prepare?{params}')
    links = json.loads(body)
    with urllib.request.urlopen(server + links['preview'], timeout=90) as response:
        assert response.headers['Content-Disposition'].startswith('inline;')
        html = response.read()
    assert '聊天记录报告'.encode() in html
    assert '查看依据'.encode() in html
    assert b'echarts' not in html
    for _ in range(2):
        with urllib.request.urlopen(server + links['download'], timeout=90) as response:
            assert response.headers['Content-Disposition'].startswith('attachment;')
            assert int(response.headers['Content-Length']) == len(html)
            assert response.read() == html


def test_mobile_export_contains_only_timestamp_and_sender(server):
    query = urllib.parse.urlencode({'contact': 'demo_contact'})
    with urllib.request.urlopen(f'{server}/api/mobile?{query}', timeout=90) as response:
        payload = json.load(response)
        assert response.headers['Content-Disposition'].startswith('attachment;')
    assert set(payload) == {'format', 'contact', 'source', 'messages'}
    assert payload['format'] == 'chat-journal-timing-v1'
    assert payload['source'] == 'demo'
    rows = payload['messages']
    assert len(rows) > 100
    assert all(isinstance(ts, int) and side in (0, 1) for ts, side in rows)
    assert rows == sorted(rows, key=lambda row: row[0])


def test_full_report_embeds_hypotheses_and_katex(server):
    params = urllib.parse.urlencode({'contact': 'demo_contact', 'sections': 'summary,symmetry,response'})
    _, body = fetch(f'{server}/api/report/prepare?{params}')
    links = json.loads(body)
    with urllib.request.urlopen(server + links['preview'], timeout=90) as response:
        html = response.read().decode('utf-8')
    assert 'data-tex' in html
    assert 'data-hypothesis="symmetry"' in html
    assert 'window.__REPORT_SECTIONS__=["summary", "symmetry", "response"]' in html
    assert 'katex' in html
    assert html.count('<script>') >= 3


def test_analysis_payload_includes_hypotheses(server):
    contact = urllib.parse.quote('演示好友')
    _, body = fetch(f'{server}/api/analysis?contact={contact}')
    payload = json.loads(body)
    items = payload['hypotheses']
    assert [item['code'] for item in items] == [f'H{index}' for index in range(1, 9)]
    assert all(item['null_tex'] and item['alt_tex'] and item['test'] for item in items)
    assert payload['notation']
