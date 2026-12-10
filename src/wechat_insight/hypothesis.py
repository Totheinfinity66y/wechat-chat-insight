"""Explicit statistical hypotheses, one per part of the report.

Every entry states a null and an alternative hypothesis in LaTeX, names the test
that was used together with its assumptions, and reports the observed statistic,
a two-sided p-value, an effect size with a 95% interval, and the decision taken
at alpha = 0.05 (also checked against a Bonferroni threshold for the family of
tests on this page).

Nothing here describes feelings or relationship quality: each test concerns an
observable property of the message log.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.special import ndtr
from scipy.stats import chi2 as chi2_dist
from scipy.stats import theilslopes

ALPHA = 0.05
Z95 = 1.959963984540054
FAMILY = 8  # number of confirmatory tests reported on the same page


# ---------------------------------------------------------------- formatting

def _fmt_p(p: float | None) -> str:
    if p is None:
        return '—'
    if p < 0.0001:
        return '< 0.0001'
    if p < 0.001:
        return f'{p:.5f}'
    if p < 0.01:
        return f'{p:.4f}'
    return f'{p:.3f}'


def _pval(p: float | None) -> str:
    """Full phrase: ``p = 0.018`` or ``p < 0.0001``."""
    text = _fmt_p(p)
    return f'p < {text[1:].strip()}' if text.startswith('<') else f'p = {text}'


def _pp(value: float) -> str:
    """Signed percentage points, e.g. +6.2 pp."""
    return f'{value * 100:+.1f} 个百分点'


def _ci(lo: float, hi: float, scale: float = 100.0) -> str:
    return f'95% CI [{lo * scale:+.1f}, {hi * scale:+.1f}]'


def _slope_text(value: float, unit: str) -> str:
    digits = 3 if abs(value) >= 0.0005 else 4
    return f'{value:+.{digits}f}{unit}'


# ------------------------------------------------------------------- tests

def _proportion_test(k: int, n: int, p0: float = 0.5) -> tuple[float, float]:
    """Two-sided normal-approximation binomial test with continuity correction."""
    sd = math.sqrt(n * p0 * (1 - p0))
    if n == 0 or sd == 0:
        return 0.0, 1.0
    diff = k - n * p0
    z = math.copysign(max(abs(diff) - 0.5, 0.0) / sd, diff)
    return float(z), float(2 * ndtr(-abs(z)))


def _wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - half) / denom, (centre + half) / denom


def _newcombe(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Difference of two proportions with a Newcombe hybrid-score interval."""
    if n1 == 0 or n2 == 0:
        return 0.0, -1.0, 1.0
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = _wilson(k1, n1)
    l2, u2 = _wilson(k2, n2)
    diff = p1 - p2
    low = diff - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    high = diff + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return diff, low, high


def _event_counts(times: np.ndarray, events: np.ndarray, grid: np.ndarray) -> np.ndarray:
    out = np.zeros(len(grid))
    if not events.any():
        return out
    unique, counts = np.unique(times[events], return_counts=True)
    out[np.searchsorted(grid, unique)] = counts
    return out


def _logrank(t1: np.ndarray, e1: np.ndarray, t2: np.ndarray, e2: np.ndarray):
    """Two-sample log-rank test on right-censored waiting times."""
    if len(t1) == 0 or len(t2) == 0:
        return None
    grid = np.unique(np.concatenate([t1, t2]))
    s1, s2 = np.sort(t1), np.sort(t2)
    at1 = len(t1) - np.searchsorted(s1, grid, side='left')
    at2 = len(t2) - np.searchsorted(s2, grid, side='left')
    d1 = _event_counts(t1, e1, grid)
    d2 = _event_counts(t2, e2, grid)
    at_risk, deaths = at1 + at2, d1 + d2
    mask = (at_risk >= 2) & (deaths > 0)
    if not mask.any():
        return None
    share = at1[mask] / at_risk[mask]
    expected = (deaths[mask] * share).sum()
    variance = (deaths[mask] * share * (1 - share)
                * (at_risk[mask] - deaths[mask]) / (at_risk[mask] - 1)).sum()
    observed = d1[mask].sum()
    if variance <= 0:
        return None
    chi = float((observed - expected) ** 2 / variance)
    return chi, float(chi2_dist.sf(chi, 1))


def _mann_kendall(values: np.ndarray):
    """Mann–Kendall trend test with the standard tie correction."""
    x = np.asarray(values, dtype=float)
    n = len(x)
    if n < 4:
        return None
    s = 0.0
    for i in range(n - 1):
        s += float(np.sign(x[i + 1:] - x[i]).sum())
    _, counts = np.unique(x, return_counts=True)
    var = (n * (n - 1) * (2 * n + 5) - float(np.sum(counts * (counts - 1) * (2 * counts + 5)))) / 18
    if var <= 0:
        return None
    z = (s - math.copysign(1.0, s)) / math.sqrt(var) if s else 0.0
    return float(z), float(2 * ndtr(-abs(z)))


def _bootstrap_slope(days: np.ndarray, values: np.ndarray, rounds: int = 1200, seed: int = 11):
    rng = np.random.default_rng(seed)
    picks = []
    n = len(days)
    for _ in range(rounds):
        index = rng.integers(0, n, n)
        x, y = days[index], values[index]
        if len(np.unique(x)) < 2:
            continue
        picks.append(theilslopes(y, x).slope)
    if len(picks) < 50:
        return None
    return float(np.percentile(picks, 2.5)), float(np.percentile(picks, 97.5))


def _bh(pvalues: np.ndarray) -> np.ndarray:
    """Benjamini–Hochberg adjusted p-values."""
    n = len(pvalues)
    order = np.argsort(pvalues)
    adjusted = np.empty(n)
    running = 1.0
    for rank in range(n - 1, -1, -1):
        index = order[rank]
        running = min(running, pvalues[index] * n / (rank + 1))
        adjusted[index] = running
    return adjusted


# ------------------------------------------------------------- presentation

def _entry(**fields) -> dict:
    base = {
        'id': '', 'code': '', 'kicker': '', 'title': '', 'question': '', 'rationale': '',
        'null_tex': '', 'alt_tex': '', 'alt_note': '',
        'test': '', 'assumption': '', 'n': None, 'n_label': '',
        'stat_tex': '', 'stat_text': '', 'p': None, 'p_text': '—', 'p_label': None,
        'effect_tex': '', 'effect_text': '', 'effect_ci': '',
        'decision': 'na', 'verdict': '', 'plain': '', 'caveat': '', 'headline': '',
        'alpha': ALPHA, 'bonferroni_alpha': round(ALPHA / FAMILY, 5),
        'passes_bonferroni': False, 'available': True, 'extra': [],
    }
    base.update(fields)
    base['p_text'] = _fmt_p(base['p'])
    base['passes_bonferroni'] = bool(base['p'] is not None and base['p'] < ALPHA / FAMILY)
    if base['decision'] == 'reject' and not base['passes_bonferroni']:
        base['verdict'] = f'{base["verdict"]}（未达族阈值）'
        if base['plain']:
            base['plain'] += (f'判定按单个检验的 α = {ALPHA:g}；同页 8 项检验的族阈值是 '
                              f'α′ = {ALPHA / FAMILY:.5f}，这一项没有越过它，读作"值得注意"比"确定"更稳妥。')
    return base


def _missing(**fields) -> dict:
    fields.setdefault('decision', 'na')
    fields.setdefault('available', False)
    fields.setdefault('plain', fields.get('verdict', '当前样本不足，暂不检验。'))
    return _entry(**fields)


def _verdict(decision: str, p: float | None) -> str:
    if decision == 'reject':
        return '偏离随机预期的幅度较大'
    if decision == 'retain':
        return '未见明显偏离随机预期'
    return '样本不足，暂不判断'


# ------------------------------------------------------------------- H1..H8

def symmetry(payload: dict) -> dict:
    meta = payload['meta']
    mine, peer = int(meta['me']), int(meta['peer'])
    n = mine + peer
    common = dict(
        id='symmetry', code='H1', kicker='SYMMETRY',
        title='双方的发言量是否对等？',
        question='把系统提示和无法归属的消息排除后，两个人贡献的消息条数是否各占一半？',
        rationale='发言量对等是"互动对称"最弱的可测形式。它不能证明投入相等，但如果连这一条都不成立，'
                  '后面关于"谁更主动"的判断就需要更谨慎的限定条件。',
        null_tex=r'\pi_{\mathrm{me}} = 0.5',
        alt_tex=r'\pi_{\mathrm{me}} \neq 0.5',
        test='二项检验（正态近似 + 连续性校正，双侧）',
        assumption='每条可归属消息的发送方视为独立伯努利试验；H₀ 下 p = 0.5。',
        n_label=f'可归属消息 {n:,} 条（我 {mine:,} / 对方 {peer:,}）',
        stat_tex='z', effect_tex=r'\hat{\pi}_{\mathrm{me}} - 0.5',
        caveat='消息条数受回复长度影响：一句话拆成几条发，会抬高计数。所以"条数对等"不等于"投入对等"。',
    )
    if n < 30:
        return _missing(**common, verdict='可归属消息少于 30 条，二项检验的正态近似不可靠。')
    z, p = _proportion_test(mine, n)
    share = mine / n
    lo, hi = _wilson(mine, n)
    decision = 'reject' if p < ALPHA else 'retain'
    gap = share - 0.5
    if decision == 'reject':
        lead = '我方' if gap > 0 else '对方'
        plain = (f'在 {n:,} 条可归属消息中，我方占 {share:.1%}。以"各占一半"为零假设，'
                 f'这一偏离在统计上显著（{_pval(p)}），{lead}的消息更多，'
                 f'相差 {abs(gap) * 100:.1f} 个百分点（{_ci(lo - 0.5, hi - 0.5)}）。')
    else:
        plain = (f'在 {n:,} 条可归属消息中，我方占 {share:.1%}，与 50% 的差距没有超出抽样波动'
                 f'（{_pval(p)}，{_ci(lo - 0.5, hi - 0.5)}），不能拒绝"发言量对等"。')
    return _entry(**common, n=n, stat_text=f'z = {z:.2f}', p=p, decision=decision,
                  verdict=_verdict(decision, p), effect_text=_pp(gap),
                  effect_ci=_ci(lo - 0.5, hi - 0.5), plain=plain)


def initiation(payload: dict) -> dict:
    rows = {row['minutes']: row for row in payload['sessions']['thresholds']}
    common = dict(
        id='initiation', code='H2', kicker='INITIATION',
        title='谁更常发起一段对话？',
        question='把"超过 30 分钟没说话"当作一段对话的结束，新的一段由谁先开口？',
        rationale='发起比例测的是"谁先打破沉默"，与消息总量无关。若双方发言量悬殊，发起比例仍可能持平，'
                  '所以这一条必须单独检验。',
        null_tex=r'\pi_{\mathrm{me}}^{\mathrm{init}} = 0.5',
        alt_tex=r'\pi_{\mathrm{me}}^{\mathrm{init}} \neq 0.5',
        test='二项检验（正态近似 + 连续性校正，双侧）；敏感性分析用 15 / 30 / 60 分钟三种阈值',
        assumption='各段对话的发起方相互独立；H₀ 下每段由任一方发起的概率相同。',
        stat_tex='z', effect_tex=r'\hat{\pi}_{\mathrm{me}}^{\mathrm{init}} - 0.5',
        caveat='阈值是人为设定的：改成 15 或 60 分钟，会话的切分就会变。因此下面同时报告三种阈值下的检验，'
               '结论应在三种阈值下方向一致才值得采信。',
    )
    main = rows.get(30) or (rows[min(rows)] if rows else None)
    if main is None:
        return _missing(**common, verdict='没有可用的会话切分。')
    starts_me, starts_peer = int(main['init_me']), int(main['init_peer'])
    n = starts_me + starts_peer
    if n < 12:
        return _missing(**common, n=n, verdict=f'30 分钟阈值下只有 {n} 段会话，样本太少。')
    z, p = _proportion_test(starts_me, n)
    share = starts_me / n
    lo, hi = _wilson(starts_me, n)
    decision = 'reject' if p < ALPHA else 'retain'
    sensitivity = []
    for minutes in sorted(rows):
        row = rows[minutes]
        total = int(row['init_me']) + int(row['init_peer'])
        if total < 12:
            sensitivity.append({'minutes': minutes, 'text': f'{minutes} 分钟：样本不足（{total} 段）',
                                'pass': False})
            continue
        _, sub_p = _proportion_test(int(row['init_me']), total)
        share_sub = row['init_me'] / total
        sensitivity.append({'minutes': minutes,
                            'text': f'{minutes} 分钟：我发起 {row["init_me"]}/{total}（{share_sub:.0%}），{_pval(sub_p)}',
                            'pass': sub_p < ALPHA})
    consistent = len({item['pass'] for item in sensitivity if '分钟：样本不足' not in item['text']}) <= 1
    gap = share - 0.5
    if decision == 'reject':
        lead = '我方' if gap > 0 else '对方'
        headline = f'{lead}更常先开口'
        plain = (f'30 分钟阈值下共 {n} 段对话，我方发起 {starts_me} 段（{share:.1%}）。'
                 f'{lead}更常先开口（{_pp(gap)}，{_ci(lo - 0.5, hi - 0.5)}，{_pval(p)}）。'
                 + ('' if consistent else '但换一个阈值，方向就会变化，这条结论并不稳健。'))
    else:
        headline = '双方发起的次数接近'
        plain = (f'30 分钟阈值下共 {n} 段对话，我方发起 {starts_me} 段（{share:.1%}），'
                 f'与"对半"的差别不显著（{_pval(p)}）。不能拒绝"双方发起频率相同"。')
    return _entry(**common, n=n, n_label=f'30 分钟阈值下的会话 {n} 段，我发起 {starts_me} 段',
                  stat_text=f'z = {z:.2f}', p=p, decision=decision,
                  verdict=_verdict(decision, p), effect_text=_pp(gap),
                  effect_ci=_ci(lo - 0.5, hi - 0.5), plain=plain, headline=headline,
                  extra=[{'label': '敏感性分析', 'items': sensitivity,
                          'note': '三种阈值方向一致时，结论才稳健。' if consistent else
                                  '不同阈值给出不同方向，说明"谁先开口"依赖于会话如何切分。'}])


def reply(payload: dict, frame) -> dict:
    from . import analysis

    times = analysis.response_times(frame)
    mine_t, mine_e = times['我']
    peer_t, peer_e = times['对方']
    common = dict(
        id='response', code='H3', kicker='RESPONSE LATENCY',
        title='谁的回应更快？',
        question='当一方刚说完、轮到另一方接话时，两边的等待时间分布是否相同？',
        rationale='这是一条关于等待时间分布的假设。用生存分析而不是平均值，是因为等待时间右偏严重，'
                  '而且总有"到最后也没接"的记录（右删失）；直接求平均会把这两种情况算错。',
        null_tex=r'S_{\mathrm{me}}(t) = S_{\mathrm{peer}}(t)\quad \forall t \geq 0',
        alt_tex=r'S_{\mathrm{me}}(t) \neq S_{\mathrm{peer}}(t)\quad \exists t \geq 0',
        alt_note='S(t) 为"等待超过 t 仍未接话"的概率',
        test='两样本对数秩检验（log-rank，双侧）',
        assumption='删失与等待时间无关（"到最后没接"视为随机删失）；观察上限 12 小时。',
        n_label=f'接话机会：我 {len(mine_t):,} 次 / 对方 {len(peer_t):,} 次',
        stat_tex=r'\chi^2_1',
        effect_tex=(r'\hat{p}_{\mathrm{me}}(5\,\mathrm{min}) - '
                    r'\hat{p}_{\mathrm{peer}}(5\,\mathrm{min})'),
        caveat='"接话"只表示同一方再次发出消息，不代表读到了、更不代表回复的是同一件事。'
               '若一方习惯连发多条，等待时间会被拉长。',
    )
    result = _logrank(mine_t, mine_e, peer_t, peer_e)
    if result is None or len(mine_t) < 20 or len(peer_t) < 20:
        return _missing(**common, verdict='接话记录太少，无法比较等待时间分布。')
    chi, p = result
    near_me = int((mine_t <= 300).sum())
    near_peer = int((peer_t <= 300).sum())
    diff, low, high = _newcombe(near_me, len(mine_t), near_peer, len(peer_t))
    decision = 'reject' if p < ALPHA else 'retain'
    row = {item['name']: item for item in payload['response']['by_person']}
    med_me = row['我']['median_min']
    med_peer = row['对方']['median_min']

    def median_text(value):
        return f'{value:.2f} 分钟' if value is not None else '未降到一半'

    if decision == 'reject':
        lead = '我方' if diff > 0 else '对方'
        headline = f'{lead}回应更快'
        plain = (f'两组的等待时间分布不同（log-rank χ² = {chi:.2f}，{_pval(p)}）。'
                 f'5 分钟内接上的比例：我 {near_me / len(mine_t):.1%}、对方 {near_peer / len(peer_t):.1%}，'
                 f'相差 {diff * 100:+.1f} 个百分点（{_ci(low, high)}），'
                 f'{lead}的回应更快。中位等待：我 {median_text(med_me)}、对方 {median_text(med_peer)}。')
    else:
        headline = '两边回应速度接近'
        plain = (f'两组的等待时间分布没有显著差异（log-rank χ² = {chi:.2f}，{_pval(p)}）。'
                 f'5 分钟内接上的比例：我 {near_me / len(mine_t):.1%}、对方 {near_peer / len(peer_t):.1%}'
                 f'（差 {diff * 100:+.1f} 个百分点，{_ci(low, high)}）。'
                 '不能拒绝"两边等待时间分布相同"。')
        if low > 0 or high < 0:
            plain += ('5 分钟这一个点上的区间不含 0，而整体曲线检验不显著——两者是比较不同的统计量，'
                      '判定以事先设定的对数秩检验为准。')
    return _entry(**common, n=len(mine_t) + len(peer_t), stat_text=f'χ²₁ = {chi:.2f}', p=p,
                  decision=decision, verdict=_verdict(decision, p),
                  effect_text=_pp(diff), effect_ci=_ci(low, high), plain=plain, headline=headline,
                  extra=[{'label': '分组描述', 'items': [
                      {'minutes': 300, 'text': f'我：中位等待 {median_text(med_me)}，5 分钟内 {near_me / len(mine_t):.1%}',
                       'pass': False},
                      {'minutes': 301, 'text': f'对方：中位等待 {median_text(med_peer)}，5 分钟内 {near_peer / len(peer_t):.1%}',
                       'pass': False}], 'note': '中位数在曲线没有降到 50% 时报告为"未降到一半"。'}])


def burst(payload: dict) -> dict:
    row = payload['burstiness']
    common = dict(
        id='burst', code='H4', kicker='BURSTINESS',
        title='聊天是否成串发生？',
        question='把消息时刻放在同一小时内随机重排后，真实的聚簇程度是否依然更强？',
        rationale='消息不是均匀发生的。"成串"意味着围绕某小时内的活动模式仍然保留，'
                  '而不是仅仅因为某些小时本来就活跃。用置换检验构造零分布，避免假设间隔服从某个分布。',
        null_tex=(r'B_{\mathrm{obs}} \sim F_{\mathrm{null}}'),
        alt_tex=(r'B_{\mathrm{obs}} > F_{\mathrm{null}}^{-1}(0.95)'),
        alt_note='B 为同一小时内间隔的突发性系数，取值 (-1, 1)',
        test='置换检验：同一小时的次数固定，时刻在小时内均匀重排，B = 400 次',
        assumption='H₀ 下，给定每小时的消息数，时刻在小时内均匀且独立。',
        n_label=f'同一小时内的间隔 {row.get("intra_gaps", 0):,} 个（全部间隔 {row.get("all_gaps", 0):,} 个）',
        stat_tex='B_{\\mathrm{obs}}', effect_tex=r'B_{\mathrm{obs}} - \mathbb{E}[F_{\mathrm{null}}]',
        caveat='这个检验只回答"是否成串"。它不区分"两人来回快"和"一方连发"，两者都会让 B 变大。',
    )
    if not row.get('intra_gaps'):
        return _missing(**common, verdict='同一小时内的消息太少，无法估计突发性。')
    p = float(row['tail_p'])
    observed = float(row['observed'])
    spread = row.get('null_sd') or 0.0
    z = (observed - row['null_mean']) / spread if spread else None
    decision = 'reject' if p < ALPHA else 'retain'
    effect = observed - row['null_mean']
    if decision == 'reject':
        plain = (f'同一小时内的 {row["intra_gaps"]:,} 个间隔中，突发性系数 B = {observed:.3f}，'
                 f'高于随机重排的 95% 分位 {row["p95"]:.3f}（置换检验 {_pval(p)}）。'
                 '消息确实成串：聊起来是连续的几来几回，而不是零散地发。')
    elif observed < row['null_lo']:
        plain = (f'B = {observed:.3f}，落在随机重排的左尾（2.5% 分位 {row["null_lo"]:.3f} 以下）。'
                 f'上行检验不能拒绝 H₀（{_pval(p)}）：同一小时内反而比随机更均匀，'
                 '这通常意味着消息被均匀分散，而不是连着发。')
    else:
        plain = (f'B = {observed:.3f}，没有超过随机重排的 95% 分位 {row["p95"]:.3f}'
                 f'（{_pval(p)}）：不能拒绝"给定每小时条数后时刻随机分布"。')
    return _entry(**common, n=int(row['intra_gaps']), stat_text=f'B = {observed:.3f}', p=p,
                  decision=decision, verdict=_verdict(decision, p),
                  effect_text=f'{effect:+.3f}',
                  effect_ci=f'零分布均值 {row["null_mean"]:.3f}，95% 分位 {row["p95"]:.3f}',
                  plain=plain,
                  extra=[{'label': '分散程度', 'items': [
                      {'minutes': 0, 'text': f'标准化偏离 z = {z:.2f}' if z is not None else '标准化偏离：—',
                       'pass': False},
                      {'minutes': 1, 'text': f'零假设均值 {row["null_mean"]:.3f}，标准差 {spread:.3f}',
                       'pass': False}],
                          'note': 'z 是观测值相对零分布的位置，仅作参考，判定仍以置换检验的 p 值为准。'}])


def sync(payload: dict) -> dict:
    data = payload['circadian']
    row = data.get('sync')
    common = dict(
        id='sync', code='H5', kicker='CIRCADIAN SYNC',
        title='两人的作息是否同步？',
        question='把同一天两人 24 小时的活跃形状做余弦相似度，是否高于把日期随机错配后的水平？',
        rationale='如果两人总在相近的时段出现，"作息一致"会在同一天内表现为高相似度。'
                  '用置换检验把"同一天一起聊天"和"作息本身接近"区分开：错配日期后仍然偏高，才说明是作息而非对话本身。',
        null_tex=r'\rho_{\mathrm{obs}} \sim F_{\mathrm{null}}',
        alt_tex=r'\rho_{\mathrm{obs}} > F_{\mathrm{null}}^{-1}(0.95)',
        alt_note='ρ 为同一天两人小时分布（已归一化）的余弦相似度均值',
        test='分层置换检验：在"同月 × 是否周末"层内打乱日期配对，B = 400 次',
        assumption='H₀ 下，同层内任意两天的配对可以互换。',
        n_label=f'双方都发过消息的日期 {int(row["days"])} 天' if row else '配对日期不足',
        stat_tex=r'\rho_{\mathrm{obs}}',
        effect_tex=r'\rho_{\mathrm{obs}} - \mathbb{E}[\rho_{\mathrm{null}}]',
        caveat='同一次对话本身就会让两边的时间戳重合，所以高相似度一部分来自"在一起聊天"，'
               '不能单独当作作息一致的证据；分层置换只能部分扣除这一点。',
    )
    if not row:
        return _missing(**common, verdict='双方在同一天都发过消息的日子少于 4 天，无法做配对检验。')
    p = float(row.get('p', 1.0))
    decision = 'reject' if p < ALPHA else 'retain'
    effect = row['value'] - row['null_mean']
    if decision == 'reject':
        plain = (f'在 {row["days"]} 个双方都有消息的日子里，同一天的小时分布相似度 ρ = {row["value"]:.3f}，'
                 f'高于错配日期后的 95% 分位 {row["p95"]:.3f}（置换检验 {_pval(p)}）。'
                 '两人的活跃时段确实更接近。')
    else:
        plain = (f'相似度 ρ = {row["value"]:.3f}，没有超过错配日期后的 95% 分位 {row["p95"]:.3f}'
                 f'（{_pval(p)}）：不能拒绝"相似度与随机配对相同"。'
                 '这段记录还不足以说明作息一致。')
    return _entry(**common, n=row['days'], stat_text=f'ρ = {row["value"]:.3f}', p=p,
                  decision=decision, verdict=_verdict(decision, p),
                  effect_text=f'{effect:+.3f}',
                  effect_ci=f'零分布均值 {row["null_mean"]:.3f}，95% 分位 {row["p95"]:.3f}', plain=plain)


def trend(payload: dict) -> dict:
    daily = payload['daily']
    totals = np.array([row['total'] for row in daily], dtype=float)
    common = dict(
        id='trend', code='H6', kicker='TEMPORAL TREND',
        title='聊天量随时间有单调趋势吗？',
        question='逐日消息条数是否随时间单向上升或下降（不指定线性形式）？',
        rationale='月度柱状图容易被单日峰值带偏。Mann–Kendall 检验只看"后面比前面大还是小"的符号，'
                  '对离群值和偏态更稳健；效应量用 Theil–Sen 斜率，同样不受极端值影响。',
        null_tex=r'\tau_{\mathrm{MK}} = 0',
        alt_tex=r'\tau_{\mathrm{MK}} \neq 0',
        alt_note='τ 为 Mann–Kendall 趋势相关系数（带并列值校正）',
        test='Mann–Kendall 趋势检验（含并列值校正，双侧）+ Theil–Sen 斜率',
        assumption='H₀ 下观测序列与时间独立同分布（允许并列值）。',
        n_label=f'观测自然日 {len(daily)} 天',
        stat_tex='z_{\\mathrm{MK}}',
        effect_tex=r'\hat{\beta}_{\mathrm{Sen}}\ \text{（条/30 天）}',
        caveat='未做季节调整；聊天量受同步完整性影响——早期记录若未完整同步，会伪造出"上升趋势"。',
    )
    if len(totals) < 14:
        return _missing(**common, verdict='观测天数少于 14 天，趋势检验没有意义。')
    result = _mann_kendall(totals)
    if result is None:
        return _missing(**common, verdict='逐日条数全部相同，无法估计趋势。')
    z, p = result
    slope, _, low, high = theilslopes(totals, np.arange(len(totals)))
    decision = 'reject' if p < ALPHA else 'retain'
    per_month = slope * 30
    crosses = low <= 0 <= high
    if decision == 'reject':
        direction = '上升' if slope > 0 else '下降'
        plain = (f'逐日条数呈{direction}趋势（Mann–Kendall z = {z:.2f}，{_pval(p)}）：'
                 f'Theil–Sen 斜率约 {per_month:+.1f} 条/30 天（{_ci(low, high, 30)}）。')
        if crosses:
            plain += '斜率区间跨过 0：方向显著，但幅度还不能定论。'
    else:
        plain = (f'没有检出单调趋势（z = {z:.2f}，{_pval(p)}）；'
                 f'Theil–Sen 斜率 {per_month:+.1f} 条/30 天，区间跨过 0。'
                 '这段时间的聊天量更像围绕一个水平波动，而不是持续走高或走低。')
    return _entry(**common, n=len(totals), stat_text=f'z = {z:.2f}', p=p, decision=decision,
                  verdict=_verdict(decision, p), effect_text=f'{per_month:+.1f} 条/30 天',
                  effect_ci=_ci(low, high, 30), plain=plain)


def convergence(payload: dict) -> dict:
    block = payload['language']
    common = dict(
        id='convergence', code='H7', kicker='LINGUISTIC CONVERGENCE',
        title='两人的说话方式是否越来越像？',
        question='把记录按 3 天切段，双方潜在语义相似度（扣除错配基线后）随时间是否有单调变化？',
        rationale='"越聊越像"是一个关于时间趋势的假设，不是一个关于水平高低的假设。'
                  '因此先减去"把两边错开几段时间比较"所得的基线，再对剩余的超出量做趋势检验。',
        null_tex=r'\beta = 0,\quad \beta = \frac{d}{dt}\left(\mathrm{sim}_{\mathrm{semantic}} - \mathrm{sim}_{\mathrm{shifted}}\right)',
        alt_tex=r'\beta \neq 0',
        test='Theil–Sen 斜率 + 分块自助法 95% 区间；Mann–Kendall 趋势检验',
        assumption='相邻 3 天窗口的语料可视为同一分布下的样本；已扣除的基线只校正了"最近聊同一件事"的一部分影响。',
        n_label=(f'合格的三日窗口 {len(block["blocks"])} 个' if block.get('blocks') else '暂无可比窗口'),
        stat_tex='z_{\\mathrm{MK}}',
        effect_tex=r'\hat{\beta}_{\mathrm{Sen}}\ \text{（每周）}',
        caveat='TF-IDF + SVD 的相似度受词汇量、话题更替和样本量共同影响；话题靠近很容易被"最近在聊同一件事"带偏，'
               '错配基线也只能部分扣除。',
    )
    if not block.get('available'):
        return _missing(**common, verdict=block.get('reason', '文本不足，无法比较说话方式。'))
    days = np.array([row['day'] for row in block['blocks']], dtype=float)
    excess = np.array([row['excess'] for row in block['blocks']], dtype=float)
    if len(days) < 6:
        return _missing(**common, n=len(days), verdict=f'合格窗口只有 {len(days)} 个，趋势估计不稳定。')
    result = _mann_kendall(excess)
    slope = theilslopes(excess, days).slope
    bounds = _bootstrap_slope(days, excess)
    decision = 'na'
    p = None if result is None else result[1]
    if result is not None:
        decision = 'reject' if p < ALPHA else 'retain'
    z = None if result is None else result[0]
    weekly = slope * 7
    ci_text = (f'95% CI [{bounds[0] * 7:+.3f}, {bounds[1] * 7:+.3f}]' if bounds
               else '自助区间不可用')
    crosses = bool(bounds and bounds[0] <= 0 <= bounds[1])
    if decision == 'reject':
        direction = '上升' if slope > 0 else '下降'
        plain = (f'扣除错配基线后的语义相似度呈{direction}趋势（Mann–Kendall {_pval(p)}），'
                 f'约 {_slope_text(weekly, "/周")}（{ci_text}）。')
        plain += ('幅度很小，单看它不足以断言"越聊越像"。' if crosses is False and abs(weekly) < 0.02
                  else '方向显著，但幅度有限，应结合话题内容理解。')
    else:
        plain = (f'扣除错配基线后的语义相似度没有显著趋势（{_pval(p)}），'
                 f'斜率约 {_slope_text(weekly, "/周")}（{ci_text}）。'
                 '这段记录不支持"说话方式随时间系统性靠近"。')
    return _entry(**common, n=len(days), stat_text=f'z = {z:.2f}' if z is not None else '—',
                  p=p, decision=decision, verdict=_verdict(decision, p),
                  effect_text=_slope_text(weekly, '/周'), effect_ci=ci_text, plain=plain)


def vocabulary(payload: dict, keyword: dict) -> dict:
    rows = keyword.get('log_odds') or []
    tested = int(keyword.get('log_odds_tested') or len(rows))
    common = dict(
        id='words', code='H8', kicker='LEXICAL DIVERGENCE',
        title='两人的用词习惯是否有差异？',
        question='在控制总词量之后，同一个词在双方口中出现的相对频率是否不同？',
        rationale='直接比词频会被"谁说得更多"混淆。用带信息先验的对数几率（Monroe 等, 2008）把词量归一，'
                  '再用 Benjamini–Hochberg 控制多重比较下的错误发现率。',
        null_tex=r'\delta_i = 0\quad \forall i \in V',
        alt_tex=r'\exists i \in V,\ \delta_i \neq 0',
        alt_note='δᵢ 为词 i 在双方之间的对数几率差',
        test='信息先验对数几率（α = 0.5）+ BH-FDR 控制（q = 0.05）',
        assumption='词在各自语料中服从多项分布；稀有词通过先验收缩，避免小样本造成的假差异。',
        n_label=(f'有效词次：我 {int(keyword.get("tokens_me") or 0):,} / '
                 f'对方 {int(keyword.get("tokens_peer") or 0):,}；参与检验的词 {tested:,} 个'
                 f'（下表列出 |z| 最大的 {min(len(rows), 40)} 个）'),
        stat_tex=r'\max_i |z_i|',
        effect_tex=r'\delta_i / \sigma_i',
        caveat='分词会漏掉谐音、缩写和单字；方括号表情、图片和语音不进入词表。'
               '用词差异反映话题与习惯，不代表态度好坏。',
    )
    if not rows:
        return _missing(**common, verdict='可用正文太少，无法比较用词。')
    p = float(min(row['q'] for row in rows))
    top = max(rows, key=lambda row: abs(row['z']))
    decision = 'reject' if p < 0.05 else 'retain'
    effect = abs(top['z'])
    if decision == 'reject':
        plain = (f'在 {tested:,} 个可检验的词中，有 {sum(1 for row in rows if row["q"] < 0.05)} 个在双方之间存在差异'
                 f'（BH-FDR q < 0.05）。最强的是"{top["word"]}"：'
                 f'{"我方" if top["z"] > 0 else "对方"}更常用（z = {top["z"]:+.2f}）。')
    else:
        plain = ('控制词量后，没有词在双方之间存在可靠差异（BH-FDR q ≥ 0.05）：'
                 '这段记录里两人的用词分布难以区分。')
    return _entry(**common, n=len(rows), stat_text=f'|z|max = {effect:.2f}', p=p,
                  p_label='最小 q 值（BH-FDR 校正后）',
                  decision=decision, verdict=_verdict(decision, p),
                  effect_text=f'{top["word"]}（z = {top["z"]:+.2f}）',
                  effect_ci='BH-FDR 校正后的 q 值', plain=plain,
                  extra=[{'label': '差异最大的词', 'items': [
                      {'minutes': index, 'text': f'{row["word"]}：z = {row["z"]:+.2f}，q = {row["q"]:.4f}，'
                                                  f'我 {row["me"]} / 对方 {row["peer"]}',
                       'pass': row['q'] < 0.05}
                      for index, row in enumerate(sorted(rows, key=lambda item: -abs(item['z']))[:5])],
                          'note': 'z 为正表示我方更常用，为负表示对方更常用。'}])


def build(payload: dict, keyword: dict | None = None, frame=None) -> list[dict]:
    keyword = keyword or {}
    items = [symmetry(payload), initiation(payload)]
    if frame is not None:
        items.append(reply(payload, frame))
    items.extend([burst(payload), sync(payload), trend(payload), convergence(payload),
                  vocabulary(payload, keyword)])
    for index, item in enumerate(items, start=1):
        item.setdefault('code', f'H{index}')
        item['index'] = index
    return items


def takeaways(items: list[dict], contact: str = '') -> list[dict]:
    """Two headline cards driven by H2 and H3, so the summary matches the tests."""
    index = {item['id']: item for item in items}
    out = []
    for key, label in (('initiation', '谁更主动'), ('response', '谁接话更及时')):
        item = index.get(key)
        if not item:
            continue
        out.append({
            'label': label,
            'title': item.get('headline') or '样本不足，暂不判断',
            'basis': (f"{item['code']} · {item['test'].split('；')[0]}：{item['stat_text']}，"
                      f"{'p < ' + item['p_text'][1:].strip() if item['p_text'].startswith('<') else 'p = ' + item['p_text']}；{item['n_label']}。"),
        })
    return out


def notation() -> list[dict]:    return [
        {'symbol': r'\pi_{\mathrm{me}}', 'meaning': '我方消息占全部可归属消息的比例'},
        {'symbol': r'\pi_{\mathrm{me}}^{\mathrm{init}}', 'meaning': '由我方开启的会话比例'},
        {'symbol': r'S(t)', 'meaning': '等待超过 t 仍未接话的概率（生存函数）'},
        {'symbol': r'B', 'meaning': '同一小时内消息间隔的突发性系数，取值 (-1, 1)'},
        {'symbol': r'\rho', 'meaning': '同一天两人 24 小时活跃分布（归一化后）的余弦相似度'},
        {'symbol': r'\tau_{\mathrm{MK}}', 'meaning': 'Mann–Kendall 趋势相关的标准化统计量'},
        {'symbol': r'\beta', 'meaning': 'Theil–Sen 稳健斜率'},
        {'symbol': r'\delta_i', 'meaning': '词 i 在双方之间的对数几率差'},
        {'symbol': r'\alpha', 'meaning': '显著性水平；本文取 0.05，族错误率校正后为 0.00625'},
    ]
