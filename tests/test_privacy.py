import json
import threading
import urllib.parse
import urllib.request

import pandas as pd
import pytest

from wechat_insight import privacy, sample, words
from wechat_insight.server import State, serve


@pytest.fixture()
def server():
    httpd = serve(demo=True, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()
    httpd.server_close()


def fetch(url):
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.status, response.read()


def test_demo_has_seven_contacts_with_peer_and_elder_labels():
    items = sample.contacts()
    assert len(items) == 7
    assert items[0]['wxid'] == 'demo_contact'
    assert [item['label'] for item in items[1:4]] == ['小林', '阿岚', '小周']
    assert [item['label'] for item in items[4:]] == ['王姨', '李叔', '陈伯']
    assert [item['wxid'] for item in items[1:4]] == ['demo_peer_1', 'demo_peer_2', 'demo_peer_3']
    assert [item['wxid'] for item in items[4:]] == ['demo_elder_1', 'demo_elder_2', 'demo_elder_3']


def test_demo_conversations_use_their_own_seed():
    state = State(demo=True)
    first = state.conversation('演示好友')
    peer = state.conversation('demo_peer_1')
    assert (first.wxid, first.remark) == ('demo_contact', '演示好友')
    assert (peer.wxid, peer.remark) == ('demo_peer_1', '小林')
    assert not first.frame.equals(peer.frame)
    assert len(peer.frame) > 100


def test_masked_bundle_hides_contact_identity_and_shards():
    state = State(demo=True)
    payload = state.bundle('演示好友', None, None, mask=True)
    text = json.dumps({key: value for key, value in payload.items() if key != 'frame'},
                      ensure_ascii=False, default=str)
    assert payload['meta']['contact'] == privacy.MASK_CONTACT
    assert payload['meta']['nickname'] == privacy.MASK_CONTACT
    assert payload['meta']['remark'] == privacy.MASK_CONTACT
    assert payload['meta']['wxid'] == privacy.MASK_WXID
    assert payload['meta']['shards'] == privacy.MASK_SHARDS
    assert payload['meta']['masked'] is True
    assert '演示好友' not in text
    assert 'demo_contact' not in text
    assert '本次读取的消息分库' not in text
    assert privacy.MASK_NOTE in payload['notes']


def test_redaction_removes_a_word_from_tables_and_narratives():
    state = State(demo=True)
    normal = state.bundle('演示好友', None, None)
    word = normal['words']['top'][0]['word']
    masked = state.bundle('演示好友', None, None, mask=True, redact=word)
    assert masked['words']['redacted_count'] >= 1
    for row in masked['words']['top']:
        assert word not in row['word']
    for row in masked['words']['log_odds']:
        assert word not in row['word']
    for part in masked['words']['per_month'].values():
        for key in ('top', 'me', 'peer'):
            for row in part[key]:
                assert word not in row['word']
    for row in masked['words']['phrases']:
        assert word not in row['phrase']
    for row in masked['words']['emoji']:
        assert word not in row['name']
    text = json.dumps({key: value for key, value in masked.items() if key != 'frame'},
                      ensure_ascii=False, default=str)
    assert word not in text


def test_redact_parsing_dedupes_casefolds_and_matches_substrings():
    assert privacy.parse_redact(' Foo，bar\nfoo;  ') == ('foo', 'bar')
    assert privacy.is_sensitive('FooBar', 'foo')
    assert privacy.is_sensitive('foobar', 'bar')
    assert not privacy.is_sensitive('x', 'ab')
    assert privacy.signature('a,b') == privacy.signature('b,a')
    assert '晚安' not in privacy.signature('晚安')


def test_wordcloud_exclusion_happens_before_counting():
    assert all('晚安' not in token for token in words.tokens('晚安宝宝 晚安', {'晚安'}))
    counts = words.count([('我', '晚安宝宝 晚安')], exclude={'晚安'})
    assert '晚安' not in counts['overall']
    assert sum(counts['overall'].values()) >= 1
    if words.font_path():
        frame = pd.DataFrame({'kind': [1], 'sender': ['我'], 'body': ['晚安宝宝'],
                              'date': pd.to_datetime(['2026-11-01'])})
        png = words.cloud(frame, exclude={'晚安', '宝宝'})
        assert png[:8] == b'\x89PNG\r\n\x1a\n'


def test_masked_offline_report_contains_no_originals(server):
    _, body = fetch(f'{server}/api/analysis?contact=demo_contact')
    word = json.loads(body)['words']['top'][0]['word']
    query = urllib.parse.urlencode({'contact': 'demo_contact', 'mask': '1',
                                    'redact': word, 'sections': 'story'})
    with urllib.request.urlopen(f'{server}/api/report?{query}', timeout=120) as response:
        html = response.read().decode('utf-8')
        disposition = response.headers['Content-Disposition']
    assert '聊天洞察报告-已脱敏' in html
    assert '联系人 A' in html
    for token in ('演示好友', 'demo_contact', word):
        assert token not in html
    assert '已脱敏' in urllib.parse.unquote(disposition)


def test_masked_analysis_embeds_cloud_and_hides_contact(server):
    query = urllib.parse.urlencode({'contact': 'demo_contact', 'mask': '1',
                                    'redact': '晚安', 'start': '2020-01-01', 'end': '2030-12-31'})
    _, body = fetch(f'{server}/api/analysis?{query}')
    payload = json.loads(body)
    if words.font_path():
        cloud = payload['clouds']['全部']
        assert cloud.startswith('data:image/png;base64,')
    else:
        # No CJK font on this runner: the masked path returns no cloud rather
        # than falling back to unfiltered words or a wxid-bearing URL.
        assert payload['clouds'] == {}
    assert payload['meta']['contact'] == privacy.MASK_CONTACT
    text = json.dumps(payload, ensure_ascii=False)
    for token in ('demo_contact', '演示好友', '晚安'):
        assert token not in text


def test_plain_analysis_cloud_url_and_wordcloud_route_keep_privacy_parameters(server):
    plain = urllib.parse.urlencode({'contact': 'demo_contact', 'redact': '晚安'})
    _, body = fetch(f'{server}/api/analysis?{plain}')
    cloud = json.loads(body)['clouds']['全部']
    parsed = urllib.parse.parse_qs(urllib.parse.urlparse(cloud).query)
    assert parsed['contact'] == ['demo_contact'] and parsed['redact'] == ['晚安']
    query = urllib.parse.urlencode({'contact': 'demo_contact', 'mask': '1',
                                    'redact': '晚安', 'start': '2020-01-01', 'end': '2030-12-31'})
    if words.font_path():
        status, image = fetch(f'{server}/api/wordcloud?{query}')
        assert status == 200 and image.startswith(b'\x89PNG\r\n\x1a\n')
