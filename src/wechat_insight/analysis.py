"""Statistical analysis of one conversation. Pure functions over a tidy DataFrame."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

import numpy as np
import pandas as pd
from scipy.stats import theilslopes
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

PEOPLE = ('我', '对方')
SYSTEM_CODES = {10000, 10002}
STYLE = [r'你们|我们|他们|她们|我|你|他|她|它|咱', r'这个|那个|这些|那些|这里|那里',
         r'因为|所以|但是|而且|如果|虽然|不过|然后', r'没有|不是|不能|不要|没|不',
         r'很|太|更|特别|有点|挺|蛮', r'吗|呢|吧|啊|呀|啦|嘛|哦|哇', r'的|地|得|了|着|过']
KIND_NAMES = {1: '文本', 3: '图片', 34: '语音', 43: '视频', 47: '表情', 49: '应用消息', 50: '通话'}


def base_kind(value) -> int:
    return int(value) & 0xFFFFFFFF


def prepare(frame: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    work = frame.copy()
    work['kind'] = work.kind.map(base_kind)
    if start:
        work = work[work.dt >= pd.Timestamp(start, tz='Asia/Shanghai')]
    if end:
        work = work[work.dt < pd.Timestamp(end, tz='Asia/Shanghai') + pd.Timedelta(days=1)]
    work = work.dropna(subset=['sender'])
    work = work[~work.kind.isin(SYSTEM_CODES)].copy()
    work['date'] = work.dt.dt.normalize()
    work['hour'] = work.dt.dt.hour
    work['dow'] = work.dt.dt.dayofweek
    order = ['ts', 'sort', 'local'] + (['shard'] if 'shard' in work.columns else [])
    work = work.sort_values(order, kind='mergesort').reset_index(drop=True)
    return work


def daily_series(frame: pd.DataFrame) -> list[dict]:
    if frame.empty:
        return []
    index = pd.date_range(frame.date.min(), frame.date.max(), freq='D', tz='Asia/Shanghai')
    grouped = frame.groupby(['date', 'sender']).size().unstack(fill_value=0).reindex(index, fill_value=0)
    for person in PEOPLE:
        if person not in grouped:
            grouped[person] = 0
    text = frame[frame.kind.eq(1)].groupby('date').size().reindex(index, fill_value=0)
    total = grouped.sum(axis=1)
    rolling = total.rolling(7, min_periods=1).mean()
    return [{'date': day.strftime('%Y-%m-%d'), 'total': int(total[day]), 'me': int(grouped['我'][day]),
             'peer': int(grouped['对方'][day]), 'text': int(text[day]),
             'system': int(total[day] - grouped['我'][day] - grouped['对方'][day]),
             'ma7': round(float(rolling[day]), 2), 'ma7_n': min(7, position + 1)}
            for position, day in enumerate(index)]


def monthly_series(daily: list[dict]) -> list[dict]:
    if not daily:
        return []
    frame = pd.DataFrame(daily)
    frame['month'] = frame.date.str.slice(0, 7)
    out = []
    for month, part in frame.groupby('month'):
        peak = part.loc[part.total.idxmax()]
        top5 = part.total.nlargest(5).sum()
        month_days = int(pd.Timestamp(month + '-01').days_in_month)
        partial = pd.Timestamp(part.date.iloc[0]).day != 1 or pd.Timestamp(part.date.iloc[-1]).day != month_days
        out.append({'month': month, 'total': int(part.total.sum()), 'me': int(part.me.sum()),
                    'peer': int(part.peer.sum()), 'text': int(part.text.sum()),
                    'active_days': int((part.total > 0).sum()), 'calendar_days': int(len(part)),
                    'month_days': month_days, 'partial': bool(partial),
                    'avg_active': round(float(part.loc[part.total > 0, 'total'].mean()), 1) if (part.total > 0).any() else 0.0,
                    'avg_day': round(float(part.total.mean()), 1),
                    'peak_date': peak.date, 'peak_total': int(peak.total),
                    'top5_share': round(float(top5 / part.total.sum()), 4) if part.total.sum() else 0.0})
    return out


def streaks(daily: list[dict]) -> dict:
    longest_active = longest_gap = 0
    active_run = gap_run = 0
    run_start = None
    gap_start = gap_end = None
    for row in daily:
        if row['total'] > 0:
            active_run += 1
            gap_run = 0
            run_start = None
            longest_active = max(longest_active, active_run)
        else:
            if gap_run == 0:
                run_start = row['date']
            gap_run += 1
            active_run = 0
            if gap_run > longest_gap:
                longest_gap = gap_run
                gap_start = run_start
                gap_end = row['date']
    return {'longest_active': longest_active, 'longest_gap': longest_gap,
            'gap_start': gap_start, 'gap_end': gap_end}


GAP_BUCKETS = [
    (0, 10, '<10 秒'), (10, 30, '10–30 秒'), (30, 60, '30–60 秒'),
    (60, 120, '1–2 分'), (120, 300, '2–5 分'), (300, 600, '5–10 分'),
    (600, 1800, '10–30 分'), (1800, 3600, '30–60 分'), (3600, 7200, '1–2 时'),
    (7200, 14400, '2–4 时'), (14400, 43200, '4–12 时'), (43200, 86400, '12–24 时'),
    (86400, 259200, '1–3 天'), (259200, 604800, '3–7 天'),
    (604800, 2592000, '7–30 天'), (2592000, float('inf'), '>30 天'),
]


def rhythm(frame: pd.DataFrame) -> dict:
    """How long people wait between consecutive messages, as a distribution."""
    seconds = frame.ts.to_numpy(dtype=np.int64)
    gaps = np.diff(seconds)
    gaps = gaps[gaps >= 0]
    if not len(gaps):
        return {'gaps': 0, 'hist': [], 'median_bucket': 0}
    q = np.percentile(gaps, [10, 25, 50, 75, 90, 99])
    hist = []
    for low, high, label in GAP_BUCKETS:
        count = int(((gaps >= low) & (gaps < high)).sum())
        hist.append({'label': label, 'n': count, 'share': round(100 * count / len(gaps), 1)})
    median = float(q[2])
    within = lambda limit: round(float(100 * np.mean(gaps <= limit)), 1)
    return {
        'gaps': int(len(gaps)),
        'p10': int(q[0]), 'p25': int(q[1]), 'median_sec': int(q[2]), 'median_min': round(median / 60, 1),
        'p75': int(q[3]), 'p90': int(q[4]), 'p99': int(q[5]),
        'within_1': within(60), 'within_5': within(300),
        'within_30': within(1800), 'within_60': within(3600),
        'longest_min': round(float(gaps.max()) / 60, 1),
        'median_bucket': next((index for index, (low, high, _) in enumerate(GAP_BUCKETS)
                               if low <= median < high), 0),
        'hist': hist,
    }


def km_curve(times: np.ndarray, events: np.ndarray, limit: int = 260) -> list[list[float]]:
    order = np.argsort(times)
    times, events = times[order], events[order]
    points, first = np.unique(times, return_index=True)
    failures = np.add.reduceat(events.astype(int), first)
    curve = np.cumprod(1 - failures / (len(times) - first))
    index = np.unique(np.linspace(0, len(points) - 1, min(limit, len(points))).astype(int))
    return [[round(float(points[i]) / 60, 3), round(float(curve[i]), 4)] for i in index]


def _opportunities(frame: pd.DataFrame, from_last: bool) -> pd.DataFrame:
    seconds = frame.ts.to_numpy()
    sender = frame.sender.to_numpy()
    begins = np.r_[0, np.flatnonzero(sender[1:] != sender[:-1]) + 1]
    ends = np.r_[begins[1:] - 1, len(frame) - 1]
    origin = seconds[ends if from_last else begins]
    following = np.r_[seconds[begins[1:]], np.inf]
    horizon = 12 * 3600
    time = np.minimum(following - origin, horizon)
    return pd.DataFrame({'responder': np.where(sender[begins] == '我', '对方', '我'),
                         'time': time, 'event': following - origin <= horizon})


def response_times(frame: pd.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Waiting time and event flag per responder, for survival comparisons."""
    primary = _opportunities(frame, False)
    return {person: (primary.loc[primary.responder.eq(person), 'time'].to_numpy(),
                     primary.loc[primary.responder.eq(person), 'event'].to_numpy())
            for person in PEOPLE}


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    """Wilson score interval for k successes out of n, returned in percent."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(100 * max(0.0, center - half), 2), round(100 * min(1.0, center + half), 2)]


def response(frame: pd.DataFrame) -> dict:
    primary, alternative = _opportunities(frame, False), _opportunities(frame, True)
    result = []
    for person in PEOPLE:
        part = primary[primary.responder.eq(person)]
        alt = alternative[alternative.responder.eq(person)]
        points, curve = None, None
        order = np.argsort(part.time.to_numpy())
        times, events = part.time.to_numpy()[order], part.event.to_numpy()[order]
        if not len(times):
            result.append({'name': person, 'opportunities': 0, 'censored': 0,
                           'median_min': None, 'within_1': 0.0, 'within_5': 0.0,
                           'within_30': 0.0, 'alt_within_5': 0.0, 'risk': [0, 0, 0], 'km': [],
                           'censor': [],
                           'within_1_n': 0, 'within_5_n': 0, 'within_30_n': 0,
                           'within_1_ci': None, 'within_5_ci': None, 'within_30_ci': None})
            continue
        unique, first = np.unique(times, return_index=True)
        failures = np.add.reduceat(events.astype(int), first)
        curve = np.cumprod(1 - failures / (len(times) - first))
        points = unique
        half = np.flatnonzero(curve <= 0.5)
        alt_curve = km_curve(alt.time.to_numpy(), alt.event.to_numpy())

        def within(limit):
            return round(float(100 * (1 - curve[np.searchsorted(points, limit, side='right') - 1])), 1) \
                if limit >= points[0] else 0.0

        alt_300 = alt.time.le(300).mean() * 100
        counts = {limit: int(part.time.le(limit).sum()) for limit in (60, 300, 1800)}
        result.append({'name': person, 'opportunities': int(len(part)), 'censored': int((~part.event).sum()),
                       'median_min': round(float(points[half[0]]) / 60, 2) if len(half) else None,
                       'within_1': within(60), 'within_5': within(300), 'within_30': within(1800),
                       'alt_within_5': round(float(alt_300), 1),
                       'risk': [int(part.time.ge(t).sum()) for t in (60, 300, 1800)],
                       'censor': [round(float(t) / 60, 3) for t in part.loc[~part.event, 'time'].to_numpy()],
                       'within_1_n': counts[60], 'within_5_n': counts[300], 'within_30_n': counts[1800],
                       'within_1_ci': wilson_ci(counts[60], len(part)),
                       'within_5_ci': wilson_ci(counts[300], len(part)),
                       'within_30_ci': wilson_ci(counts[1800], len(part)),
                       'km': km_curve(part.time.to_numpy(), part.event.to_numpy())})
    return {'by_person': result}


def sessions(frame: pd.DataFrame) -> dict:
    out = []
    for minutes in (15, 30, 60):
        work = frame.assign(session=frame.ts.diff().gt(minutes * 60).cumsum())
        stats = work.groupby('session').agg(start=('dt', 'first'), end=('dt', 'last'),
                                           initiator=('sender', 'first'), count=('sender', 'size'),
                                           people=('sender', 'nunique'), turns=('sender', lambda s: 1 + int(s.ne(s.shift()).iloc[1:].sum())))
        stats['duration'] = (stats.end - stats.start).dt.total_seconds() / 60
        stats = stats.iloc[1:-1]
        if stats.empty:
            continue
        starts = stats.initiator.value_counts()
        both = stats.people.eq(2)
        init_me = int(starts.get('我', 0))
        init_peer = int(starts.get('对方', 0))
        me_rows = stats.loc[stats.initiator.eq('我')]
        peer_rows = stats.loc[stats.initiator.eq('对方')]
        me_both_n = int(me_rows.people.eq(2).sum())
        peer_both_n = int(peer_rows.people.eq(2).sum())
        out.append({'minutes': minutes, 'count': int(len(stats)),
                    'init_me': init_me, 'init_peer': init_peer,
                    'both_share': round(float(100 * both.mean()), 1),
                    'me_both': round(float(100 * stats.loc[stats.initiator.eq('我'), 'people'].eq(2).mean()), 1) if stats.initiator.eq('我').any() else 0.0,
                    'peer_both': round(float(100 * stats.loc[stats.initiator.eq('对方'), 'people'].eq(2).mean()), 1) if stats.initiator.eq('对方').any() else 0.0,
                    'me_both_n': me_both_n, 'peer_both_n': peer_both_n,
                    'init_me_ci': wilson_ci(init_me, len(stats)),
                    'init_peer_ci': wilson_ci(init_peer, len(stats)),
                    'me_both_ci': wilson_ci(me_both_n, len(me_rows)) if len(me_rows) else None,
                    'peer_both_ci': wilson_ci(peer_both_n, len(peer_rows)) if len(peer_rows) else None,
                    'median_messages': int(stats['count'].median()), 'median_turns': int(stats.turns.median()),
                    'median_minutes': round(float(stats.duration.median()), 1)})
    return {'thresholds': out}


def _intra_hour_gaps(seconds: np.ndarray) -> np.ndarray:
    """Gaps between consecutive messages that fall inside the same clock hour."""
    hours = seconds // 3600
    order = np.lexsort((seconds, hours))
    ordered, ordered_hours = seconds[order], hours[order]
    gaps = np.diff(ordered)
    return gaps[ordered_hours[1:] == ordered_hours[:-1]]


def _burst(gaps: np.ndarray) -> float:
    if len(gaps) < 3 or np.mean(gaps) == 0:
        return 0.0
    ratio = np.std(gaps) / np.mean(gaps)
    return float((ratio - 1) / (ratio + 1))


def burstiness(frame: pd.DataFrame, simulations: int = 400, seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    seconds = frame.ts.to_numpy()
    gaps = np.diff(seconds)
    hours = seconds // 3600
    intra = _intra_hour_gaps(seconds)
    observed = _burst(intra)
    null = []
    for _ in range(simulations):
        jittered = hours * 3600 + rng.integers(0, 3600, len(seconds))
        null.append(_burst(_intra_hour_gaps(jittered)))
    null = np.array(null)
    p = (1 + np.count_nonzero(null >= observed)) / (simulations + 1)
    memory = float(np.corrcoef(np.log1p(intra[:-1]), np.log1p(intra[1:]))[0, 1]) if len(intra) > 3 else 0.0
    percentiles = np.percentile(gaps, [10, 50, 90, 99])
    hist, edges = np.histogram(null, bins=22)
    return {'observed': round(observed, 3), 'null_mean': round(float(null.mean()), 3),
            'null_sd': round(float(null.std(ddof=1)), 3) if len(null) > 1 else 0.0,
            'null_min': round(float(null.min()), 3), 'null_max': round(float(null.max()), 3),
            'simulations': int(simulations),
            'null_lo': round(float(np.percentile(null, 2.5)), 3),
            'null_hi': round(float(np.percentile(null, 97.5)), 3),
            'tail_p': round(float(p), 4), 'memory': round(memory, 3),
            'p95': round(float(np.percentile(null, 95)), 3),
            'p10': int(percentiles[0]), 'p50': int(percentiles[1]), 'p90': int(percentiles[2]), 'p99': int(percentiles[3]),
            'zero_share': round(float(100 * np.mean(intra == 0)), 1),
            'intra_gaps': int(len(intra)), 'all_gaps': int(len(gaps)),
            'hist': [{'x': round(float((edges[i] + edges[i + 1]) / 2), 3), 'n': int(hist[i])} for i in range(len(hist))]}


def circadian(frame: pd.DataFrame, simulations: int = 400, seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    hourly = frame.groupby(['hour', 'sender']).size().unstack(fill_value=0).reindex(range(24), fill_value=0)
    for person in PEOPLE:
        if person not in hourly:
            hourly[person] = 0
    totals = {person: int(hourly[person].sum()) for person in PEOPLE}
    curve = [{'hour': int(hour), 'me': int(hourly['我'][hour]), 'peer': int(hourly['对方'][hour]),
              'me_pct': round(100 * hourly['我'][hour] / totals['我'], 2) if totals['我'] else 0.0,
              'peer_pct': round(100 * hourly['对方'][hour] / totals['对方'], 2) if totals['对方'] else 0.0}
             for hour in range(24)]
    grid = frame.groupby(['dow', 'hour']).size().unstack(fill_value=0).reindex(index=range(7), columns=range(24), fill_value=0)
    calendar_dates = pd.date_range(frame.date.min(), frame.date.max(), freq='D', tz='Asia/Shanghai')
    weekday_days = calendar_dates.day_of_week.value_counts()
    active_weekday_days = frame.date.drop_duplicates().dt.day_of_week.value_counts()
    heat = []
    for dow in range(7):
        days = int(weekday_days.get(dow, 0))
        active_days = int(active_weekday_days.get(dow, 0))
        for hour in range(24):
            n = int(grid.loc[dow, hour])
            heat.append({'dow': dow, 'hour': hour, 'n': n, 'days': days,
                         'active_days': active_days,
                         'avg': round(float(n / days), 2) if days else None})

    dates = pd.date_range(frame.date.min(), frame.date.max(), freq='D', tz='Asia/Shanghai')
    full = pd.MultiIndex.from_product([dates, range(24)], names=['date', 'hour'])
    counts = frame.groupby(['date', 'hour', 'sender']).size().unstack(fill_value=0).reindex(full, fill_value=0)
    for person in PEOPLE:
        if person not in counts:
            counts[person] = 0
    matrices = [counts[person].to_numpy().reshape(-1, 24) for person in PEOPLE]
    have_both = (matrices[0].sum(axis=1) > 0) & (matrices[1].sum(axis=1) > 0)
    days = dates[have_both]
    sync = None
    if len(days) >= 4:
        first, second = (normalize(matrix[have_both]) for matrix in matrices)
        strata = [np.flatnonzero((days.month == month) & ((days.dayofweek >= 5) == weekend))
                  for month in np.unique(days.month) for weekend in (False, True)]
        strata = [index for index in strata if len(index) > 1]
        selected = np.concatenate(strata) if strata else np.arange(len(days))
        left, right = first[selected], second[selected]
        same = float(np.einsum('ij,ij->i', left, right).mean())
        null = []
        for _ in range(simulations):
            perm = np.arange(len(days))
            for index in (strata or [np.arange(len(days))]):
                perm[index] = rng.permutation(index)
            null.append(float(np.einsum('ij,ij->i', left, second[perm[selected]]).mean()))
        null = np.array(null)
        sync = {'value': round(same, 3), 'null_mean': round(float(null.mean()), 3),
                'null_sd': round(float(null.std(ddof=1)), 3) if len(null) > 1 else 0.0,
                'simulations': int(simulations),
                'lo': round(float(np.percentile(null, 2.5)), 3), 'hi': round(float(np.percentile(null, 97.5)), 3),
                'p95': round(float(np.percentile(null, 95)), 3),
                'p': round(float((1 + np.count_nonzero(null >= same)) / (simulations + 1)), 4),
                'days': int(len(days)), 'null': [round(float(value), 4) for value in null]}
    peak = {person: int(max(range(24), key=lambda hour: hourly[person][hour])) if totals[person] else None
            for person in PEOPLE}
    return {'hourly': curve, 'heat': heat, 'sync': sync, 'peak': peak, 'totals': totals}


def _text(value) -> str:
    if not isinstance(value, str):
        return ''
    text = unicodedata.normalize('NFKC', value.lower())
    if '通过了你的朋友验证请求' in text:
        return ''
    return re.sub(r'\s+', ' ', re.sub(r'https?://\S+', ' ', text)).strip()


def language(frame: pd.DataFrame) -> dict:
    text = frame[frame.kind.eq(1)].copy()
    text['clean'] = text.body.map(_text)
    text = text[text.clean.ne('')]
    if text.empty:
        return {'available': False, 'reason': '没有可用正文，无法做语言相似度分析。'}
    start = frame.date.min()
    text['block'] = (text.date - start).dt.days // 3
    candidate_blocks = int((frame.date.max() - frame.date.min()).days // 3) + 1
    blocks_with_text = int(text['block'].nunique())
    corpus = []
    for block, part in text.groupby('block'):
        if start + pd.Timedelta(days=3 * (int(block) + 1)) > frame.date.max() + pd.Timedelta(days=1):
            continue
        sides = [part.loc[part.sender.eq(person), 'clean'].tolist() for person in PEOPLE]
        if any(len(side) < 15 or sum(len(item) for item in side) < 150 for side in sides):
            continue
        corpus.append((int(block), *[(' '.join(side), len(side)) for side in sides]))
    if len(corpus) < 4:
        return {'available': False, 'reason': f'合格的三日窗口只有 {len(corpus)} 个，少于 4 个，暂不计算趋势。'}
    documents = [entry[0] for _, a, b in corpus for entry in (a, b)]
    vectorizer = TfidfVectorizer(analyzer='char', ngram_range=(2, 3), min_df=2,
                                 max_features=18000, sublinear_tf=True)
    no_features = {'available': False, 'reason': '重复出现的词片段太少，暂不计算语言相似度。'}
    try:
        matrix = vectorizer.fit_transform(documents)
    except ValueError:
        return no_features
    if matrix.shape[1] < 2:
        return no_features
    components = min(8, matrix.shape[0] - 2, matrix.shape[1] - 1)
    latent = normalize(TruncatedSVD(n_components=components, random_state=123).fit_transform(matrix))
    lexical = (matrix[::2].multiply(matrix[1::2])).sum(axis=1).A1
    semantic = np.sum(latent[::2] * latent[1::2], axis=1)
    style = []
    for _, (left, _), (right, _) in corpus:
        rates = np.array([[len(re.findall(pattern, doc)) / max(1, len(re.findall(r'\w', doc)))
                           for pattern in STYLE] for doc in (left, right)])
        both = rates.sum(axis=0)
        mask = both > 0
        style.append(float((1 - np.abs(rates[0, mask] - rates[1, mask]) / both[mask]).mean()) if mask.any() else np.nan)
    baseline = []
    for index, (block, _, _) in enumerate(corpus):
        distances = [abs(block - other) for other, _, _ in corpus]
        nearest = min(distance for distance in distances if distance > 0)
        peers = [j for j, distance in enumerate(distances) if distance == nearest]
        baseline.append(float(np.mean([np.dot(latent[2 * index], latent[2 * j + 1]) / 2 +
                                       np.dot(latent[2 * j], latent[2 * index + 1]) / 2 for j in peers])))
    days = [block * 3 + 1 for block, _, _ in corpus]
    values = {'style': np.array(style), 'lexical': lexical, 'semantic': semantic, 'baseline': np.array(baseline)}
    values['excess'] = values['semantic'] - values['baseline']
    half = len(corpus) // 2
    medians = []
    for key, label in [('style', '功能词风格'), ('lexical', '字串相似度'), ('semantic', '潜在语义相似度'), ('excess', '语义减去错配基线')]:
        series = values[key]
        valid = np.isfinite(series)
        first = series[:half][valid[:half]]
        second = series[-half:][valid[-half:]]
        slope = theilslopes(series[valid], np.asarray(days)[valid]).slope * 7 if valid.sum() >= 2 else None
        medians.append({'metric': label, 'first': round(float(np.median(first)), 3) if first.size else None,
                        'second': round(float(np.median(second)), 3) if second.size else None,
                        'slope': round(float(slope), 3) if slope is not None else None})
    blocks = [{'day': days[i], 'block': block,
               'me_messages': int(a[1]), 'peer_messages': int(b[1]),
               'style': round(float(values['style'][i]), 3) if np.isfinite(values['style'][i]) else None,
               'lexical': round(float(values['lexical'][i]), 3),
               'semantic': round(float(values['semantic'][i]), 3),
               'baseline': round(float(values['baseline'][i]), 3),
               'excess': round(float(values['excess'][i]), 3)} for i, (block, a, b) in enumerate(corpus)]
    return {'available': True, 'windows': len(corpus), 'messages': int(sum(a[1] + b[1] for _, a, b in corpus)),
            'text_pool': int(len(text)), 'components': components, 'blocks': blocks, 'medians': medians,
            'candidates': candidate_blocks, 'blocks_with_text': blocks_with_text,
            'skipped': candidate_blocks - len(corpus), 'skipped_empty': candidate_blocks - blocks_with_text,
            'first_block': str(start.date())}


def build(frame: pd.DataFrame, meta: dict) -> dict:
    daily = daily_series(frame)
    monthly = monthly_series(daily)
    kinds = Counter(frame.kind)
    payload = {
        'meta': {**meta, 'first': frame.dt.min().isoformat(), 'last': frame.dt.max().isoformat(),
                 'days': int(len(daily)), 'messages': int(len(frame)),
                 'me': int((frame.sender == '我').sum()), 'peer': int((frame.sender == '对方').sum()),
                 'text': int(kinds.get(1, 0)),
                 'types': [{'code': code, 'name': KIND_NAMES.get(code, f'类型 {code}'), 'n': int(n)}
                           for code, n in kinds.most_common(8)]},
        'daily': daily, 'monthly': monthly,
        'overview': {**streaks(daily),
                     'peak': max(daily, key=lambda row: row['total']) if daily else None,
                     'active_days': int(sum(1 for row in daily if row['total'] > 0)),
                     'busiest_month': max(monthly, key=lambda row: row['total']) if monthly else None},
        'response': response(frame), 'sessions': sessions(frame), 'burstiness': burstiness(frame),
        'circadian': circadian(frame), 'language': language(frame), 'rhythm': rhythm(frame),
    }
    return payload
