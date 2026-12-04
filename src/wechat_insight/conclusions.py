"""Turn computed metrics into short Chinese conclusion paragraphs."""
from __future__ import annotations

from statistics import median


def _pct(value: float) -> str:
    return f'{value:.1f}%'


def overview(payload: dict, words: dict) -> list[str]:
    meta, daily, overview = payload['meta'], payload['daily'], payload['overview']
    if not daily:
        return []
    totals = [row['total'] for row in daily]
    zero_share = 100 * sum(1 for value in totals if value == 0) / len(totals)
    peak = overview['peak']
    lines = []
    others = meta['messages'] - meta['me'] - meta['peer']
    mix = f'、系统类 {others:,} 条' if others else ''
    lines.append(
        f'在 {meta["days"]} 个自然日里共记录 {meta["messages"]:,} 条消息，其中我 {meta["me"]:,} 条、'
        f'对方 {meta["peer"]:,} 条{mix}；'
        f'日总量中位数为 {int(median(totals))} 条，{_pct(zero_share)} 的日期没有消息。'
    )
    if peak:
        middle = median(totals)
        if middle:
            lines.append(
                f'最忙的一天是 {peak["date"]}，共 {peak["total"]} 条，相当于中位日的 '
                f'{peak["total"] / middle:.1f} 倍。'
            )
        else:
            lines.append(f'最忙的一天是 {peak["date"]}，共 {peak["total"]} 条；'
                         '一半以上的日期没有消息，中位日报文量为 0，不适合计算倍数。')
    if overview.get('busiest_month'):
        month = overview['busiest_month']
        lines.append(
            f'消息最多的月份是 {month["month"]}，合计 {month["total"]:,} 条，'
            f'其中 {month["active_days"]}/{month["calendar_days"]} 天有消息，'
            f'活跃日的日均 {month["avg_active"]} 条。'
        )
    if overview['longest_gap']:
        lines.append(
            f'连续活跃最长 {overview["longest_active"]} 天；最长空档 {overview["longest_gap"]} 天'
            f'（{overview["gap_start"]} 至 {overview["gap_end"]}）。'
        )
    if words.get('top'):
        top = words['top'][0]
        lines.append(
            f'文本侧共 {words["messages"]:,} 条可用消息、{words["tokens"]:,} 个有效词次，'
            f'“{top["word"]}”出现 {top["count"]} 次居首。'
        )
    return lines


def response(payload: dict) -> list[str]:
    people = {row['name']: row for row in payload['response']['by_person']}
    if len(people) < 2:
        return []

    def fmt(name):
        row = people[name]
        median_text = f'{row["median_min"]:.2f} 分钟' if row['median_min'] else '未降至一半'
        return (f'{name}接话：机会 {row["opportunities"]:,} 次、右删失 {row["censored"]} 次、'
                f'中位 {median_text}、5 分钟内 {_pct(row["within_5"])}（起点改为话轮末条时为 {_pct(row["alt_within_5"])}）')

    return [
        fmt('我') + '。',
        fmt('对方') + '。',
        '两个口径的差距反映连发消息的影响：从首条起算时，连续发出的几句话会拉长等待时间。'
        '这里的“接话”只表示对方再次发消息，不等于回复了具体内容。',
    ]


def sessions(payload: dict) -> list[str]:
    rows = payload['sessions']['thresholds']
    if not rows:
        return []
    main = next((row for row in rows if row['minutes'] == 30), rows[len(rows) // 2])
    lines = [
        f'以 {main["minutes"]} 分钟静默划分，得到 {main["count"]} 段相对完整的会话：'
        f'我发起 {main["init_me"]} 段、对方发起 {main["init_peer"]} 段。',
        f'{_pct(main["both_share"])} 的会话有双方参与，会话中位数为 {main["median_messages"]} 条消息、'
        f'{main["median_turns"]} 个话轮、{main["median_minutes"]} 分钟。',
    ]
    spread = [row['init_peer'] - row['init_me'] for row in rows]
    if all(value > 0 for value in spread):
        lines.append('三种静默阈值下对方发起的会话都更多，方向一致；这衡量发起行为，不代表谁更在意。')
    elif all(value < 0 for value in spread):
        lines.append('三种静默阈值下我发起的会话都更多，方向一致；这衡量发起行为，不代表谁更在意。')
    else:
        lines.append('不同静默阈值下发起方的优势会翻转，说明结论对“怎样算一段会话”敏感。')
    return lines


def burstiness(payload: dict) -> list[str]:
    row = payload['burstiness']
    if not row.get('intra_gaps'):
        return ['同一小时内相邻消息太少，无法估计突发性。']
    comparison = '高于' if row['observed'] > row['null_hi'] else '落在' if row['observed'] >= row['null_lo'] else '低于'
    lines = [
        f'全部相邻间隔的中位数是 {row["p50"]} 秒，第 90 百分位 {row["p90"]} 秒，'
        f'第 99 百分位 {row["p99"]:,} 秒；其中 {row["intra_gaps"]:,} 个间隔落在同一小时内，'
        f'同秒发出占 {_pct(row["zero_share"])}。',
        f'仅用同小时内间隔计算，突发性系数 B = {row["observed"]}，{comparison}'
        f'“保留每小时条数、打散小时内时刻”的参照区间 {row["null_lo"]}–{row["null_hi"]}'
        f'（单侧尾部比例 {row["tail_p"]}）。',
    ]
    if row['observed'] > row['null_hi']:
        lines.append('也就是说，扣掉每个小时的忙闲差异之后，消息仍然倾向于成串出现，而不是在小时内均匀到达。')
    else:
        lines.append('这个结果说明，小时内的间隔与“同一小时里随机撒点”差别不大；看似密集的聊天主要来自按小时的忙闲分布。')
    lines.append(f'同小时内相邻间隔的相关为 {row["memory"]}，只能作为持续性描述；跨天间隔不参与这个比较。')
    return lines


def circadian(payload: dict) -> list[str]:
    data = payload['circadian']
    peak = data['peak']
    hourly = {row['hour']: row for row in data['hourly']}
    lines = []
    if peak.get('我') is not None and peak.get('对方') is not None:
        lines.append(
            f'发送高峰都在 {peak["我"]} 时：我 {hourly[peak["我"]]["me_pct"]:.1f}%、'
            f'对方 {hourly[peak["对方"]]["peer_pct"]:.1f}%。'
        )
    sync = data.get('sync')
    if sync:
        lines.append(
            f'在 {sync["days"]} 个双方都有消息的日期上，同日 24 小时分布的余弦相似度为 {sync["value"]}，'
            f'同月、同工作日/周末属性的错配基线为 {sync["null_mean"]}（区间 {sync["lo"]}–{sync["hi"]}）。'
        )
        lines.append('这个差距说明双方在同一天同一时段更常同时出现；由于同一段对话本身就会贡献重合，差值不能单独解释为作息同步。')
    return lines


def language(payload: dict) -> list[str]:
    data = payload['language']
    if not data.get('available'):
        return [data.get('reason', '语言相似度分析不可用。')]
    medians = {row['metric']: row for row in data['medians']}
    style, lexical, semantic = medians['功能词风格'], medians['字串相似度'], medians['潜在语义相似度']
    excess = medians['语义减去错配基线']
    lines = [
        f'{data["windows"]} 个三日窗口、{data["messages"]:,} 条文本纳入计算。'
        f'功能词风格前后半段中位数 {style["first"]} → {style["second"]}，'
        f'字串相似度 {lexical["first"]} → {lexical["second"]}，'
        f'潜在语义相似度 {semantic["first"]} → {semantic["second"]}。',
    ]
    if semantic['second'] > semantic['first'] and lexical['second'] < lexical['first']:
        lines.append('语义接近度上升、字面重合度下降，两个指标方向相反，说明用词变像这件事并不稳定；'
                     '语义指标也容易被共同话题带动，不能直接当作关系加深的证据。')
    elif semantic['second'] > semantic['first'] and lexical['second'] >= lexical['first']:
        lines.append('三项指标方向一致向上，与“语言趋同”的预期相符；但单一会话的窗口很短，仍需更长时间验证。')
    else:
        lines.append('前后半段没有一致上升，当前记录不足以支持“语言随时间趋同”的判断。')
    lines.append(f'扣除邻近窗口错配基线后，语义超额相似度的每周变化为 {excess["slope"]:+.3f}，'
                 '基线无法完全控制话题、文本量和节日等共同变化。')
    return lines


def words_section(words: dict) -> list[str]:
    if not words.get('top'):
        return []
    top = words['top'][:5]
    lines = [f'剔除虚词后，高频词依次是 ' + '、'.join(f'{row["word"]}（{row["count"]} 次）' for row in top) + '。']
    months = words.get('months') or []
    if len(months) >= 2:
        first, last = words['per_month'][months[0]], words['per_month'][months[-1]]
        if first['top'] and last['top']:
            lines.append(
                f'{months[0]} 的高频词以“{first["top"][0]["word"]}”为首，'
                f'{months[-1]} 则以“{last["top"][0]["word"]}”为首；按月对比可以看出话题重心的移动。'
            )
    lines.append('词频只描述用词分布，不代表情绪强度；分词依赖词典，谐音、缩写和单字词会被过滤。')
    return lines
