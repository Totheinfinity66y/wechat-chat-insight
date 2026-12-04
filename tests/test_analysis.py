import pandas as pd
import pytest

from wechat_insight import analysis, conclusions, sample


@pytest.fixture(scope='module')
def bundle():
    frame = analysis.prepare(sample.frame(days=90, seed=3))
    payload = analysis.build(frame, {'contact': '演示好友', 'nickname': '演示好友', 'remark': '演示好友',
                                     'wxid': 'demo', 'shards': ['demo'], 'wal_pages': 0,
                                     'source': '演示数据', 'timezone': 'Asia/Shanghai'})
    payload['conclusions'] = {
        'overview': conclusions.overview(payload, {'top': [{'word': '晚安', 'count': 9, 'messages': 8}],
                                                   'messages': 10, 'tokens': 20}),
        'response': conclusions.response(payload),
        'sessions': conclusions.sessions(payload),
        'burstiness': conclusions.burstiness(payload),
        'circadian': conclusions.circadian(payload),
        'language': conclusions.language(payload),
    }
    return payload


def test_daily_series_is_calendar_complete(bundle):
    daily = bundle['daily']
    dates = [row['date'] for row in daily]
    assert dates == sorted(dates)
    assert len(dates) == bundle['meta']['days']
    first = pd.Timestamp(dates[0])
    last = pd.Timestamp(dates[-1])
    assert (last - first).days + 1 == len(dates)


def test_monthly_totals_match_daily(bundle):
    assert sum(row['total'] for row in bundle['monthly']) == sum(row['total'] for row in bundle['daily'])
    assert sum(row['total'] for row in bundle['daily']) == bundle['meta']['messages']


def test_sender_split_matches_meta(bundle):
    daily = bundle['daily']
    assert sum(row['me'] for row in daily) == bundle['meta']['me']
    assert sum(row['peer'] for row in daily) == bundle['meta']['peer']


def test_response_curve_shape(bundle):
    for row in bundle['response']['by_person']:
        assert 0 <= row['within_5'] <= 100
        assert row['opportunities'] >= row['censored']
        assert row['km'] and row['km'][0][1] == pytest.approx(1.0) or row['km'][0][1] > 0


def test_session_thresholds_are_ordered(bundle):
    counts = [row['count'] for row in bundle['sessions']['thresholds']]
    assert counts == sorted(counts, reverse=True)


def test_burstiness_bounds(bundle):
    row = bundle['burstiness']
    assert -1 <= row['observed'] < 1
    assert row['null_lo'] <= row['null_hi']


def test_language_blocks_are_chronological(bundle):
    block = bundle['language']
    if block['available']:
        days = [row['day'] for row in block['blocks']]
        assert days == sorted(days)
        assert len(block['medians']) == 4


def test_conclusions_are_non_empty(bundle):
    for key in ('overview', 'response', 'sessions', 'burstiness', 'circadian', 'language'):
        assert bundle['conclusions'][key], key
        assert all(isinstance(line, str) and line for line in bundle['conclusions'][key])
