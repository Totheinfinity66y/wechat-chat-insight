import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wechat_insight import cli, privacy
from wechat_insight.config import load_profile
from wechat_insight.server import Registry, State
from wechat_insight.source import Source, SourceError

CST = timezone(timedelta(hours=8))
ME = 'wxid_me'
PEER = 'wxid_peer'


def _record(label: str) -> dict:
    return {
        'enc_key': hashlib.sha256(f'key:{label}'.encode()).hexdigest(),
        'salt': hashlib.sha256(f'salt:{label}'.encode()).hexdigest()[:32],
        'size_mb': 0.1,
    }


class PlainSource(Source):
    """Source subclass using unencrypted SQLite fixtures; shard logic is unchanged."""

    def _db(self, relative: str, stats: dict | None = None) -> sqlite3.Connection:
        record = self.profile.key_for(relative)
        if not record:
            raise SourceError(f'密钥文件里没有 {relative}，无法读取。')
        if record.get('bad'):
            raise SourceError(f'{Path(relative).name} 与密钥文件不匹配，请重新提取密钥。')
        path = self._path(relative)
        if not path.is_file():
            raise SourceError(f'数据库文件不存在：{path}')
        if stats is not None:
            stats['wal_pages'] = 0
        return sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)


def _build_db(path: Path, statements) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    for sql, params in statements:
        if params is None:
            conn.execute(sql)
        elif isinstance(params, list):
            conn.executemany(sql, params)
        else:
            conn.execute(sql, params)
    conn.commit()
    conn.close()


def _contact_db(db_dir: Path, keys: dict) -> None:
    statements = [
        ('CREATE TABLE contact(username TEXT, remark TEXT, nick_name TEXT, alias TEXT)', None),
        ('INSERT INTO contact VALUES (?, ?, ?, ?)', (PEER, '测试好友', '测试好友', '')),
    ]
    _build_db(db_dir / 'contact' / 'contact.db', statements)
    keys['contact\\contact.db'] = _record('contact')


def _message_db(db_dir: Path, index: int, wxid: str, names, messages) -> None:
    table = 'Msg_' + hashlib.md5(wxid.encode()).hexdigest()
    statements = [
        ('CREATE TABLE Name2Id (rowid INTEGER PRIMARY KEY, user_name TEXT)', None),
        (f'CREATE TABLE {table} (local_id INTEGER, server_id INTEGER, create_time INTEGER, '
         'sort_seq INTEGER, real_sender_id INTEGER, local_type INTEGER, message_content TEXT)', None),
        ('INSERT INTO Name2Id(rowid, user_name) VALUES (?, ?)', list(names)),
        (f'INSERT INTO {table} VALUES (?, ?, ?, ?, ?, ?, ?)', list(messages)),
    ]
    _build_db(db_dir / 'message' / f'message_{index}.db', statements)


def _profile(tmp_path: Path, keys: dict):
    db_dir = tmp_path / 'db_storage'
    profile_dir = tmp_path / 'profile'
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / 'config.json').write_text(json.dumps({'db_dir': str(db_dir)}), encoding='utf-8')
    (profile_dir / 'all_keys.json').write_text(json.dumps(keys), encoding='utf-8')
    return load_profile(profile_dir)


def _ts(minutes: int) -> int:
    return int(datetime(2026, 12, 1, 10, 0, tzinfo=CST).timestamp()) + minutes * 60


def _three_shard_profile(tmp_path: Path):
    db_dir = tmp_path / 'db_storage'
    keys: dict = {}
    _contact_db(db_dir, keys)
    _message_db(db_dir, 0, PEER, [(1, ME), (2, PEER)], [
        (1, 100, _ts(0), 0, 1, 1, '零号-我'),
        (2, 101, _ts(1), 1, 2, 1, '零号-对方'),
    ])
    _message_db(db_dir, 1, PEER, [(1, PEER), (2, ME)], [
        (1, 200, _ts(2), 0, 1, 1, '一号-对方'),
        (2, 201, _ts(3), 1, 2, 1, '一号-我'),
    ])
    _message_db(db_dir, 2, PEER, [(1, ME), (2, PEER)], [
        (1, 300, _ts(4), 0, 1, 1, '二号-我'),
        (2, 301, _ts(5), 1, 2, 1, '二号-对方'),
    ])
    for index in range(3):
        keys[f'message\\message_{index}.db'] = _record(f'shard{index}')
    return _profile(tmp_path, keys)


def test_shard_discovery_ignores_derived_files_and_sorts_numerically(tmp_path):
    db_dir = tmp_path / 'db_storage'
    message_dir = db_dir / 'message'
    message_dir.mkdir(parents=True)
    for name in ('message_0.db', 'message_1.db', 'message_2.db', 'message_10.db',
                 'message_fts.db', 'message_resource.db', 'message_0.db-wal'):
        (message_dir / name).write_bytes(b'dummy')
    profile = _profile(tmp_path, {})
    source = PlainSource(profile)
    assert source._shards() == ['message\\message_0.db', 'message\\message_1.db',
                                'message\\message_2.db', 'message\\message_10.db']
    assert source.missing_key_shards() == ['message_0', 'message_1', 'message_2', 'message_10']


def test_conversation_merges_three_shards_without_losing_local_id_collisions(tmp_path):
    profile = _three_shard_profile(tmp_path)
    source = PlainSource(profile)
    assert source.contacts() == [{'wxid': PEER, 'remark': '测试好友', 'nickname': '测试好友',
                                  'label': '测试好友'}]
    conversation = source.conversation(PEER)
    assert conversation.shards == ['message_0', 'message_1', 'message_2']
    assert conversation.loaded_shards == ['message_0', 'message_1', 'message_2']
    assert conversation.missing_shards == []
    assert conversation.failed_shards == []
    frame = conversation.frame
    assert len(frame) == 6
    assert frame.local.tolist() == [1, 2, 1, 2, 1, 2]
    assert frame.shard.tolist() == ['message_0', 'message_0', 'message_1', 'message_1',
                                    'message_2', 'message_2']
    assert frame.body.tolist() == ['零号-我', '零号-对方', '一号-对方', '一号-我', '二号-我', '二号-对方']
    assert sum(int((frame.shard == shard).sum()) for shard in conversation.shards) == len(frame)
    senders = {(row.shard, row.local): row.sender for row in frame.itertuples()}
    # Each shard has its own Name2Id mapping: shard 1 swaps rowid 1 and 2.
    assert senders[('message_0', 1)] == '我'
    assert senders[('message_0', 2)] == '对方'
    assert senders[('message_1', 1)] == '对方'
    assert senders[('message_1', 2)] == '我'
    assert senders[('message_2', 1)] == '我'
    assert senders[('message_2', 2)] == '对方'


def _warning_profile(tmp_path: Path):
    db_dir = tmp_path / 'db_storage'
    keys: dict = {}
    _contact_db(db_dir, keys)
    messages = []
    for index in range(20):
        sender = 1 if index % 2 == 0 else 2
        body = '复习' if index % 3 else '晚安'
        messages.append((index + 1, 100 + index, _ts(index * 7), index, sender, 1, body))
    _message_db(db_dir, 0, PEER, [(1, ME), (2, PEER)], messages)
    keys['message\\message_0.db'] = _record('shard0')
    # message_1.db exists on disk but has no cached key at all.
    _message_db(db_dir, 1, PEER, [(1, ME), (2, PEER)], [
        (1, 500, _ts(300), 0, 1, 1, '缺密钥分库的消息'),
    ])
    # message_2.db has a cached key that fails decryption (salt/key mismatch).
    _message_db(db_dir, 2, PEER, [(1, ME), (2, PEER)], [
        (1, 600, _ts(400), 0, 1, 1, '坏密钥分库的消息'),
    ])
    keys['message\\message_2.db'] = {**_record('wrong-key'), 'bad': True}
    return _profile(tmp_path, keys)


def test_missing_and_invalid_shard_keys_are_reported_and_masked(tmp_path):
    profile = _warning_profile(tmp_path)
    source = PlainSource(profile)
    assert source.missing_key_shards() == ['message_1']
    conversation = source.conversation(PEER)
    assert conversation.loaded_shards == ['message_0']
    assert conversation.shards == ['message_0']
    assert conversation.missing_shards == ['message_1']
    assert conversation.failed_shards == ['message_2']
    assert len(conversation.frame) == 20
    assert '缺密钥分库的消息' not in conversation.frame.body.tolist()
    assert '坏密钥分库的消息' not in conversation.frame.body.tolist()

    state = State(profile=profile, source=source)
    payload = state.bundle(PEER, None, None)
    joined = ' '.join(payload['notes'])
    assert '缺少密钥未读取 1 个分库：message_1' in joined
    assert '密钥失效或无法读取 1 个分库：message_2' in joined
    assert len(payload['warnings']) == 2
    assert payload['meta']['messages'] == 20

    masked = State(profile=profile, source=PlainSource(profile)).bundle(PEER, None, None, mask=True)
    masked_text = json.dumps({key: value for key, value in masked.items() if key != 'frame'},
                             ensure_ascii=False, default=str)
    assert privacy.MASK_NOTE in ' '.join(masked['notes'])
    assert 'message_1' not in masked_text and 'message_2' not in masked_text
    assert '缺少密钥' in masked_text and '密钥失效' in masked_text
    assert all('message_' not in warning for warning in masked['warnings'])

    setup = Registry(demo=False, profile=profile).setup(None)
    assert setup['missing_key_shards'] == ['message_1']
    assert 'message_1' in setup['message']


def test_contacts_cli_warns_about_missing_shard_keys(tmp_path, capsys, monkeypatch):
    profile = _warning_profile(tmp_path)
    monkeypatch.setattr('wechat_insight.source.Source', PlainSource)
    assert cli.main(['--profile', str(profile.root), 'contacts']) == 0
    captured = capsys.readouterr()
    assert '缺少密钥' in captured.err and 'message_1' in captured.err
    assert 'message_1' not in captured.out


def test_group_export_flags_incomplete_shards_without_naming_them():
    import io
    import zipfile

    from wechat_insight import group, sample
    from wechat_insight.source import Conversation

    frame = sample.frame(days=40, seed=11)

    class IncompleteState:
        def conversation(self, wxid):
            return Conversation(wxid=wxid, remark=wxid, nickname=wxid, frame=frame,
                                shards=['message_0'], wal_pages=0, missing_shards=['message_1'])

    body, _ = group.build_zip(IncompleteState(), a=['one'], b=['two'],
                              a_name='A', b_name='B', start=None, end=None)
    archive = zipfile.ZipFile(io.BytesIO(body))
    text = (archive.read('README.txt').decode('utf-8')
            + archive.read('summary.json').decode('utf-8'))
    assert '缺少密钥' in text and '不完整' in text
    assert 'message_1' not in text

