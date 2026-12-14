import csv
import io
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import pytest

import wechat_insight.server as server_module
from wechat_insight import group, sample
from wechat_insight.server import State, serve
from wechat_insight.source import Conversation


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


def rows_from(archive, name):
    return list(csv.DictReader(io.StringIO(archive.read(name).decode('utf-8-sig'))))


def zip_from(body):
    return zipfile.ZipFile(io.BytesIO(body))


def demo_zip(**kwargs):
    state = State(demo=True)
    return group.build_zip(
        state, a=['demo_peer_1', 'demo_peer_2', 'demo_peer_3'],
        b=['demo_elder_1', 'demo_elder_2', 'demo_elder_3'],
        a_name='同辈', b_name='长辈', start=None, end=None, **kwargs)


def test_group_export_cases_and_group_summary_agree(server):
    query = urllib.parse.urlencode([
        ('a', 'demo_peer_1'), ('a', 'demo_peer_2'), ('a', 'demo_peer_3'),
        ('b', 'demo_elder_1'), ('b', 'demo_elder_2'), ('b', 'demo_elder_3'),
        ('a_name', '同辈'), ('b_name', '长辈'),
    ])
    status, body = fetch(f'{server}/api/group/export?{query}')
    assert status == 200
    archive = zip_from(body)
    assert set(archive.namelist()) == {'cases.csv', 'groups.csv', 'summary.json', 'README.txt'}
    cases = rows_from(archive, 'cases.csv')
    assert len(cases) == 6
    assert [row['case_id'] for row in cases] == ['A-01', 'A-02', 'A-03', 'B-01', 'B-02', 'B-03']
    assert all(row['group'] == '同辈' for row in cases[:3])
    assert all(row['group'] == '长辈' for row in cases[3:])
    groups = rows_from(archive, 'groups.csv')
    assert len(groups) == 2 * len(group.METRICS)
    for name in ('同辈', '长辈'):
        subset = [row for row in cases if row['group'] == name]
        total = sum(int(row['messages_total']) for row in subset)
        mine = sum(int(row['me_messages']) for row in subset)
        count = next(row for row in groups if row['group'] == name and row['metric'] == 'messages_total')
        assert int(count['n']) == 3
        assert float(count['mean']) * 3 == pytest.approx(total, abs=0.05)
        share = next(row for row in groups if row['group'] == name and row['metric'] == 'me_share_pct')
        assert int(share['pooled_k']) == mine
        assert int(share['pooled_n']) == total
        assert float(share['pooled_pct']) == pytest.approx(100 * mine / total, abs=0.01)
        assert float(share['ci_low']) <= float(share['pooled_pct']) <= float(share['ci_high'])


def test_group_summary_documents_columns_privacy_and_scope():
    body, filename = demo_zip()
    assert filename.startswith('分组统计-') and filename.endswith('.zip')
    archive = zip_from(body)
    summary = json.loads(archive.read('summary.json').decode('utf-8'))
    assert summary['schema_version'] == 1
    assert summary['privacy'] == {'masked': True, 'names_included': False, 'redacted_count': 0}
    assert [item['name'] for item in summary['groups']] == ['同辈', '长辈']
    assert summary['groups'][0]['cases'] == ['A-01', 'A-02', 'A-03']
    assert len(summary['columns']) == len(group.METRICS)
    readme = archive.read('README.txt').decode('utf-8')
    assert 'Welch' in readme and 'Mann–Whitney' in readme
    assert '不做显著性检验' in readme


def test_group_zip_default_has_no_names_or_wxids():
    body, _ = demo_zip()
    archive = zip_from(body)
    assert 'names.csv' not in archive.namelist()
    text = ''.join(archive.read(name).decode('utf-8-sig', 'ignore') for name in archive.namelist())
    for token in ('小林', '王姨', 'demo_peer_1', 'demo_elder_1', 'demo_contact'):
        assert token not in text


def test_group_names_mapping_is_opt_in():
    body, _ = demo_zip(include_names=True)
    archive = zip_from(body)
    assert 'names.csv' in archive.namelist()
    names = rows_from(archive, 'names.csv')
    assert len(names) == 6
    assert set(names[0]) == {'case_id', 'group', 'display_name'}
    assert {row['display_name'] for row in names} >= {'小林', '王姨'}
    cases_text = archive.read('cases.csv').decode('utf-8-sig')
    assert '小林' not in cases_text and '王姨' not in cases_text


def test_group_validation_errors_are_chinese_and_do_not_echo_wxids(server):
    def error(params):
        request = urllib.request.Request(f'{server}/api/group/export?{urllib.parse.urlencode(params)}')
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=60)
        return caught.value.code, json.loads(caught.value.read())['error']

    code, message = error([('a', 'demo_peer_1')])
    assert code == 400 and 'B 组' in message
    code, message = error([('a', 'demo_peer_1'), ('b', 'demo_peer_1')])
    assert '不能同时' in message
    too_many = [('a', f'x{index}') for index in range(26)] + [('b', f'y{index}') for index in range(25)]
    code, message = error(too_many)
    assert '50' in message
    code, message = error([('a', 'secret_person'), ('b', 'demo_elder_1')])
    assert 'secret_person' not in message
    assert 'A-01' in message


class OneWayState:
    """Minimal State stand-in whose contacts only ever send messages as 我."""

    def __init__(self):
        frame = sample.frame(days=40, seed=77)
        self.frame = frame[frame.sender == '我'].copy()

    def conversation(self, wxid):
        return Conversation(wxid=wxid, remark=wxid, nickname=wxid,
                            frame=self.frame, shards=[], wal_pages=0)


def test_group_reply_rates_are_blank_without_opportunities():
    body, _ = group.build_zip(OneWayState(), a=['one'], b=['two'],
                              a_name='A', b_name='B', start=None, end=None)
    archive = zip_from(body)
    cases = rows_from(archive, 'cases.csv')
    assert len(cases) == 2
    for row in cases:
        assert int(row['reply_me_opportunities']) == 0
        assert row['reply_me_5_pct'] == '' and row['reply_me_30_pct'] == ''
    groups = rows_from(archive, 'groups.csv')
    reply = next(row for row in groups if row['metric'] == 'reply_me_5_pct')
    assert reply['n'] == '0' and reply['mean'] == '' and reply['sd'] == ''
    assert reply['pooled_n'] == '0' and reply['pooled_pct'] == ''
    totals = next(row for row in groups if row['metric'] == 'messages_total')
    assert totals['n'] == '1' and totals['sd'] == ''


def test_contacts_endpoint_limit_matches_group_cap(server, monkeypatch):
    fake = [{'wxid': f'w{index}', 'remark': '', 'nickname': f'n{index}', 'label': f'L{index}'}
            for index in range(60)]
    monkeypatch.setattr(server_module.sample, 'contacts', lambda: fake)
    assert len(State(demo=True).contacts()) == 40
    _, body = fetch(f'{server}/api/contacts?demo=1&limit=50')
    assert len(json.loads(body)['contacts']) == 50
    _, body = fetch(f'{server}/api/contacts?demo=1&limit=999')
    assert len(json.loads(body)['contacts']) == 50
