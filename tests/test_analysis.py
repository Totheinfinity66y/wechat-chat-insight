import pandas as pd
import pytest
from datetime import datetime

from wechat_insight import analysis, conclusions, hypothesis, sample


@pytest.fixture(scope='module')
def demo_frame():
    return analysis.prepare(sample.frame(days=90, seed=3))


@pytest.fixture(scope='module')
def bundle(demo_frame):
    frame = demo_frame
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
    payload['hypotheses'] = hypothesis.build(payload, {'log_odds': [], 'tokens_me': 0, 'tokens_peer': 0}, frame)
    payload['notation'] = hypothesis.notation()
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


def test_weekday_heat_uses_calendar_days(bundle):
    heat = bundle['circadian']['heat']
    assert sum(row['days'] for row in heat if row['hour'] == 0) == bundle['meta']['days']
    for row in heat:
        assert row['days'] >= row['active_days'] >= 0
        if row['days'] == 0:
            assert row['avg'] is None
        else:
            assert row['avg'] == round(row['n'] / row['days'], 2)


def test_ma7_window_length(bundle):
    daily = bundle['daily']
    assert daily[0]['ma7_n'] == 1
    assert daily[6]['ma7_n'] == 7
    for index in range(6):
        expected = sum(row['total'] for row in daily[:index + 1]) / (index + 1)
        assert daily[index]['ma7'] == round(expected, 2)
    for index in range(6, len(daily)):
        expected = sum(row['total'] for row in daily[index - 6:index + 1]) / 7
        assert daily[index]['ma7'] == round(expected, 2)


def test_monthly_partial_flags():
    frame = analysis.prepare(sample.frame(days=90, seed=3, end=datetime(2026, 12, 9)))
    payload = analysis.build(frame, {'contact': '演示好友'})
    months = payload['monthly']
    assert months[0]['month'] == '2026-09' and months[0]['partial'] is True
    assert months[-1]['month'] == '2026-12' and months[-1]['partial'] is True
    for row in months[1:-1]:
        assert row['partial'] is False
    for row in months:
        assert row['calendar_days'] <= row['month_days']
    assert sum(row['total'] for row in months) == payload['meta']['messages']


def test_sender_split_matches_meta(bundle):
    daily = bundle['daily']
    assert sum(row['me'] for row in daily) == bundle['meta']['me']
    assert sum(row['peer'] for row in daily) == bundle['meta']['peer']


def test_response_curve_shape(bundle):
    for row in bundle['response']['by_person']:
        assert 0 <= row['within_5'] <= 100
        assert row['opportunities'] >= row['censored']
        assert row['km'] and row['km'][0][1] == pytest.approx(1.0) or row['km'][0][1] > 0


def test_wilson_ci_known_value():
    assert analysis.wilson_ci(142, 570) == pytest.approx([21.54, 28.62], abs=0.01)
    assert analysis.wilson_ci(0, 0) is None


def test_within_counts_reproduce_percentages(bundle):
    for row in bundle['response']['by_person']:
        if not row['opportunities']:
            continue
        for key in ('within_1', 'within_5', 'within_30'):
            share = 100 * row[f'{key}_n'] / row['opportunities']
            assert share == pytest.approx(row[key], abs=0.06)
            assert row[f'{key}_ci'] is not None


def test_censoring_happens_only_at_horizon(demo_frame):
    primary = analysis._opportunities(demo_frame, False)
    censored = primary.loc[~primary.event, 'time']
    assert len(censored) > 0
    assert set(censored.unique()) == {12 * 3600}


def test_response_censor_list_matches_counts(bundle):
    for row in bundle['response']['by_person']:
        assert len(row['censor']) == row['censored']
        assert all(value == 720 for value in row['censor'])


def test_session_intervals_bracket_exact_counts(bundle):
    for row in bundle['sessions']['thresholds']:
        for who, count, total, ci, n_total in (
            ('我', row['init_me'], row['count'], row['init_me_ci'], row['count']),
            ('对方', row['init_peer'], row['count'], row['init_peer_ci'], row['count']),
            ('我发起且回应', row['me_both_n'], row['init_me'], row['me_both_ci'], row['init_me']),
            ('对方发起且回应', row['peer_both_n'], row['init_peer'], row['peer_both_ci'], row['init_peer']),
        ):
            assert total == n_total
            if total:
                assert ci is not None, who
                assert ci[0] <= 100 * count / total <= ci[1]


def test_burst_null_bounds_cover_the_histogram(bundle):
    row = bundle['burstiness']
    assert row['null_min'] <= row['null_max']
    assert row['null_min'] <= row['null_mean'] <= row['null_max']
    for item in row['hist']:
        assert row['null_min'] - 0.01 <= item['x'] <= row['null_max'] + 0.01


def test_language_candidate_accounting(bundle):
    block = bundle['language']
    if not block['available']:
        return
    assert block['candidates'] == block['windows'] + block['skipped']
    assert block['skipped_empty'] == block['candidates'] - block['blocks_with_text']
    assert block['windows'] <= block['blocks_with_text'] <= block['candidates']
    for row in block['blocks']:
        assert row['me_messages'] + row['peer_messages'] > 0


def test_gap_hist_covers_every_gap(bundle):
    rhythm = bundle['rhythm']
    assert sum(bucket['n'] for bucket in rhythm['hist']) == rhythm['gaps']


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


def test_language_with_no_style_markers_uses_json_null():
    import json
    from wechat_insight import sample

    frame = analysis.prepare(sample.frame())
    frame['body'] = frame.sender.map({'我': '量子光谱现象', '对方': '量子纠缠实验'})
    result = analysis.language(frame)
    assert result['available']
    assert result['medians'][0] == {'metric': '功能词风格', 'first': None, 'second': None, 'slope': None}
    assert all(row['style'] is None for row in result['blocks'])
    json.dumps(result, allow_nan=False)


def test_streaks_report_the_longest_gap_not_the_last():
    rows = [{'date': '2025-12-30', 'total': 2}, {'date': '2025-12-31', 'total': 1}] + \
        [{'date': f'2026-01-0{day}', 'total': 0} for day in range(1, 4)] + \
        [{'date': '2026-01-04', 'total': 3}] + [{'date': '2026-01-05', 'total': 0}]
    result = analysis.streaks(rows)
    assert result['longest_gap'] == 3
    assert result['gap_start'] == '2026-01-01'
    assert result['gap_end'] == '2026-01-03'


def test_peak_ratio_skipped_when_median_is_zero():
    payload = {'meta': {'days': 3, 'messages': 5, 'me': 3, 'peer': 2},
               'daily': [{'date': '2026-01-01', 'total': 5}, {'date': '2026-01-02', 'total': 0},
                         {'date': '2026-01-03', 'total': 0}],
               'overview': {'peak': {'date': '2026-01-01', 'total': 5}, 'busiest_month': None,
                            'longest_gap': 0, 'longest_active': 1, 'gap_start': None, 'gap_end': None}}
    text = ' '.join(conclusions.overview(payload, {}))
    assert '相当于中位日' not in text
    assert '就不算“几倍”了' in text


def test_reader_summary_has_an_evidence_threshold():
    from wechat_insight.reader import takeaways

    assert all('还看不出' in finding['title'] for finding in takeaways([(0, 0)], '小林'))
    rows = []
    for day in range(6):
        at = day * 86400
        rows.extend([(at, 0), (at + 60, 1), (at + 3960, 0), (at + 4020, 1)])
    opening, reply = takeaways(rows, '小林')
    assert opening['title'] == '我更常主动开口'
    assert reply['title'] == '小林回应更及时'


def test_response_with_only_one_sender_has_an_empty_series():
    from wechat_insight import sample

    frame = analysis.prepare(sample.frame()).head(1)
    result = analysis.response(frame)
    assert sum(row['opportunities'] for row in result['by_person']) == 1
    assert any(row['km'] == [] for row in result['by_person'])


def test_conclusions_are_non_empty(bundle):
    for key in ('overview', 'response', 'sessions', 'burstiness', 'circadian', 'language'):
        assert bundle['conclusions'][key], key
        assert all(isinstance(line, str) and line for line in bundle['conclusions'][key])


def test_hypotheses_cover_every_section(bundle):
    items = bundle['hypotheses']
    assert [item['code'] for item in items] == [f'H{index}' for index in range(1, 9)]
    assert [item['id'] for item in items] == [
        'symmetry', 'initiation', 'response', 'burst', 'sync', 'trend', 'convergence', 'words']
    for item in items:
        assert item['null_tex'] and item['alt_tex']
        assert item['test'] and item['plain']
        assert item['decision'] in {'reject', 'retain', 'na'}
        if item['p'] is not None:
            assert 0.0 <= item['p'] <= 1.0
            assert item['p_text']


def test_symmetry_hypothesis_follows_the_data(bundle):
    item = next(entry for entry in bundle['hypotheses'] if entry['id'] == 'symmetry')
    meta = bundle['meta']
    assert item['n'] == meta['me'] + meta['peer']
    expected = 'reject' if item['p'] < 0.05 else 'retain'
    assert item['decision'] == expected
    sign = 1 if meta['me'] >= meta['peer'] else -1
    assert item['effect_text'].startswith('+') == (sign > 0)


def test_logrank_detects_a_clear_difference():
    import numpy as np
    fast = np.array([10, 20, 30, 40, 50, 60, 70, 80, 90, 100], dtype=float)
    slow = fast * 20
    events = np.ones(10, dtype=bool)
    chi, p = hypothesis._logrank(fast, events, slow, events)
    assert chi > 10
    assert p < 0.01


def test_mann_kendall_flags_a_monotone_series():
    import numpy as np
    rising = np.arange(60, dtype=float) + np.linspace(0, 10, 60)
    z, p = hypothesis._mann_kendall(rising)
    assert z > 3 and p < 1e-3
    # A constant series has no variance left after the tie correction.
    assert hypothesis._mann_kendall(np.full(60, 3.0)) is None
