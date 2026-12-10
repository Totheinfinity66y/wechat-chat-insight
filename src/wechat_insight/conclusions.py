"""Turn computed metrics into short, plain-Chinese conclusion paragraphs."""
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
    mix = f'、系统提示 {others:,} 条' if others else ''
    lines.append(
        f'一共记录了 {meta["days"]} 天、{meta["messages"]:,} 条消息：我发了 {meta["me"]:,} 条，'
        f'对方发了 {meta["peer"]:,} 条{mix}。'
        f'{_pct(zero_share)} 的日子里一条消息也没有。'
    )
    if peak:
        middle = median(totals)
        if middle:
            lines.append(
                f'聊得最多的一天是 {peak["date"]}，{peak["total"]} 条，'
                f'差不多是平常日子的 {peak["total"] / middle:.1f} 倍。'
            )
        else:
            lines.append(f'聊得最多的一天是 {peak["date"]}，{peak["total"]} 条。'
                         '因为一半以上的日子没有消息，就不算“几倍”了。')
    if overview.get('busiest_month'):
        month = overview['busiest_month']
        lines.append(
            f'{month["month"]} 是最热闹的一个月，共 {month["total"]:,} 条，'
            f'{month["active_days"]}/{month["calendar_days"]} 天都有消息，'
            f'有消息的日子平均每天 {month["avg_active"]} 条。'
        )
    if overview['longest_gap']:
        lines.append(
            f'最长连续聊了 {overview["longest_active"]} 天没断过；'
            f'最长一次安静了 {overview["longest_gap"]} 天'
            f'（{overview["gap_start"]} 到 {overview["gap_end"]}）。'
        )
    if words.get('top'):
        top = words['top'][0]
        lines.append(
            f'文字消息共 {words["messages"]:,} 条，用词里出现最多的是“{top["word"]}”，{top["count"]} 次。'
        )
    return lines


def response(payload: dict) -> list[str]:
    people = {row['name']: row for row in payload['response']['by_person']}
    if len(people) < 2:
        return []

    def fmt(name):
        row = people[name]
        middle = f'{row["median_min"]:.2f} 分钟' if row['median_min'] else '一直没降到一半'
        tail = f'；到观察结束时还有 {row["censored"]} 次没有下文' if row['censored'] else ''
        return (f'{name}收到消息后：一半的情况在 {middle} 内会有下一条，'
                f'5 分钟内接上的占 {_pct(row["within_5"])}，30 分钟内占 {_pct(row["within_30"])}{tail}')

    return [
        fmt('我') + '。',
        fmt('对方') + '。',
        '这里的“接上”只表示对方又发了消息，不代表读到了或者回了同一件事。'
        '如果把一句话的最后一小条当作起点，等待会显得更短——连发几句会让计时变长。',
    ]


def sessions(payload: dict) -> list[str]:
    rows = payload['sessions']['thresholds']
    if not rows:
        return []
    main = next((row for row in rows if row['minutes'] == 30), rows[len(rows) // 2])
    lines = [
        f'把“超过 {main["minutes"]} 分钟没说话”当作一段对话结束，一共切出 {main["count"]} 段：'
        f'我开头 {main["init_me"]} 段，对方开头 {main["init_peer"]} 段。',
        f'其中 {_pct(main["both_share"])} 的对话两边都说了话；'
        f'一段对话通常有 {main["median_messages"]} 条消息、来回 {main["median_turns"]} 次、持续 {main["median_minutes"]} 分钟。',
    ]
    spread = [row['init_peer'] - row['init_me'] for row in rows]
    if all(value > 0 for value in spread):
        lines.append('不管把“聊完”的标准定成 15、30 还是 60 分钟，都是对方开头更多。这只说明谁先开口，不代表谁更在意。')
    elif all(value < 0 for value in spread):
        lines.append('不管把“聊完”的标准定成 15、30 还是 60 分钟，都是我开头更多。这只说明谁先开口，不代表谁更在意。')
    else:
        lines.append('换个标准，谁开头更多就会反过来——说明这个结论不牢靠。')
    return lines


def burstiness(payload: dict) -> list[str]:
    row = payload['burstiness']
    if not row.get('intra_gaps'):
        return ['同一小时里的消息太少，没法判断聊天节奏。']
    if row['observed'] > row['null_hi']:
        verdict = '比“同一小时里随机撒点”更扎堆'
    elif row['observed'] >= row['null_lo']:
        verdict = '和“同一小时里随机撒点”差不多'
    else:
        verdict = '比随机更均匀'
    return [
        f'两条消息之间的间隔，中位数是 {row["p50"]} 秒，'
        f'第 90 百分位 {row["p90"]} 秒，最长的 1% 超过 {row["p99"]:,} 秒。'
        f'其中 {row["intra_gaps"]:,} 个间隔发生在同一小时里。',
        f'只看同一小时内的间隔，聊天节奏的随机性指标是 {row["observed"]}'
        f'（0 表示不紧不慢很均匀，越接近 1 表示越爱一阵一阵地聊）。'
        f'这个值{verdict}，参照区间是 {row["null_lo"]}–{row["null_hi"]}。',
        '换句话说：如果只看“这个小时聊了多少”，再把消息时刻随机打散，'
        + ('真实情况仍然更成串，说明聊天确实是连续几来几回，而不是零散地发。'
           if row['observed'] > row['null_hi'] else
           '真实情况和打散后差不多，说明热闹主要是因为某些小时本来就更活跃。'),
        '跨天的长间隔不参与这个比较，否则一个月的空档会把指标拉满。',
    ]


def circadian(payload: dict) -> list[str]:
    data = payload['circadian']
    peak = data['peak']
    hourly = {row['hour']: row for row in data['hourly']}
    lines = []
    if peak.get('我') is not None and peak.get('对方') is not None:
        lines.append(
            f'我最常在 {peak["我"]} 点前后发消息（占我全部的 {hourly[peak["我"]]["me_pct"]:.1f}%），'
            f'对方最常在 {peak["对方"]} 点（占 {hourly[peak["对方"]]["peer_pct"]:.1f}%）。'
        )
    sync = data.get('sync')
    if sync:
        lines.append(
            f'在 {sync["days"]} 个双方都发过消息的日子里，两人一天 24 小时的活跃形状，'
            f'相似度是 {sync["value"]}；如果把日期随机错配，平均只有 {sync["null_mean"]}。'
        )
        lines.append('这说明你们更可能在同一个时段同时出现。不过同一段对话本来就会让两边时间重合，'
                     '所以这个数字不能单独当成“作息一致”的证据。')
    return lines


def language(payload: dict) -> list[str]:
    data = payload['language']
    if not data.get('available'):
        return [data.get('reason', '文本太少，暂时没法比较说话方式。')]
    medians = {row['metric']: row for row in data['medians']}
    style, lexical, semantic = medians['功能词风格'], medians['字串相似度'], medians['潜在语义相似度']
    excess = medians['语义减去错配基线']
    first_style = style['first'] if style['first'] is not None else '无估计'
    second_style = style['second'] if style['second'] is not None else '无估计'
    lines = [
        f'把聊天按 3 天一段切开，共有 {data["windows"]} 段、{data["messages"]:,} 条文字参与比较。'
        f'前半段到后半段：说话习惯的接近程度 {first_style} → {second_style}，'
        f'用词重合度 {lexical["first"]} → {lexical["second"]}，'
        f'话题接近程度 {semantic["first"]} → {semantic["second"]}。',
    ]
    if semantic['second'] > semantic['first'] and lexical['second'] < lexical['first']:
        lines.append('话题更接近了，但用词反而没那么像——两个方向相反，说明“越聊越像”在这段记录里并不稳定。'
                     '而且话题接近很容易被“最近在聊同一件事”带偏。')
    elif semantic['second'] > semantic['first'] and lexical['second'] >= lexical['first']:
        lines.append('话题相似度上升，用词重合度持平或上升。单靠这段记录还无法判断说话风格的长期变化。')
    else:
        lines.append('前后半段没有一起变高，这段记录还不足以说明“说话方式在靠近”。')
    lines.append(f'把两边错开一段时间再比，仍然多出来的那部分，每周变化是 {excess["slope"]:+.3f}。'
                 '错位对比也无法完全排除“最近在聊同一件事”这类共同影响。')
    return lines


def words_section(words: dict) -> list[str]:
    if not words.get('top'):
        return []
    top = words['top'][:5]
    lines = [f'去掉“的、了、就是”这类词之后，出现最多的是 ' +
             '、'.join(f'{row["word"]}（{row["count"]} 次）' for row in top) + '。']
    months = words.get('months') or []
    if len(months) >= 2:
        first, last = words['per_month'][months[0]], words['per_month'][months[-1]]
        if first['top'] and last['top']:
            lines.append(
                f'{months[0]} 最常出现的是“{first["top"][0]["word"]}”，'
                f'{months[-1]} 变成了“{last["top"][0]["word"]}”，可以看出话题在移动。'
            )
    lines.append('词频只说明说了些什么，不代表心情好坏；分词也会漏掉谐音、缩写和单字。')
    return lines


def _duration(seconds) -> str:
    value = float(seconds)
    if value < 90:
        return f'{value:.0f} 秒'
    if value < 3600:
        return f'{value / 60:.1f} 分钟'
    if value < 86400:
        return f'{value / 3600:.1f} 小时'
    return f'{value / 86400:.1f} 天'


def _minute(value) -> str:
    return f'{value:g} 分钟'


def story(payload: dict, keyword: dict) -> dict:
    """Headline numbers and a short narrative, computed before any hypothesis test.

    These are descriptive data-mining findings, not accept/reject verdicts: a
    median interval, a reply probability, the peak hour, the most common word.
    """
    meta = payload['meta']
    rhythm = payload.get('rhythm') or {}
    response = {row['name']: row for row in payload.get('response', {}).get('by_person', [])}
    hourly = payload.get('circadian', {}).get('hourly') or []
    sessions = {row['minutes']: row for row in payload.get('sessions', {}).get('thresholds', [])}
    items: list[dict] = []
    lines: list[str] = []

    if rhythm.get('gaps'):
        median = _duration(rhythm['median_sec'])
        items.append({
            'key': 'rhythm', 'kicker': 'MESSAGE RHYTHM',
            'title': '两条消息之间的间隔中位数',
            'value': median,
            'hint': (f'10% 的间隔短于 {_duration(rhythm["p10"])}，90% 短于 {_duration(rhythm["p90"])}；'
                     f'{rhythm["within_1"]}% 的间隔在 1 分钟内。'),
            'basis': (f'{rhythm["gaps"]:,} 个相邻消息间隔：10/50/90 分位为 '
                      f'{_duration(rhythm["p10"])} / {median} / {_duration(rhythm["p90"])}；'
                      f'1 分钟、5 分钟、30 分钟内分别占 {rhythm["within_1"]}%、'
                      f'{rhythm["within_5"]}%、{rhythm["within_30"]}%。'),
        })
        lines.append(
            f'两条消息之间，中位数是 {median}；{rhythm["within_30"]}% 的间隔在半小时内结束，'
            f'最长的 1% 超过 {_duration(rhythm["p99"])}。'
        )

    peer, mine = response.get('对方'), response.get('我')
    if peer and peer.get('opportunities'):
        if peer.get('median_min') is not None:
            wait = _minute(peer['median_min'])
            items.append({
                'key': 'reply', 'kicker': 'REPLY LATENCY',
                'title': '对方回复的中位等待',
                'value': wait,
                'hint': (f'5 分钟内接上的概率是 {peer["within_5"]}%；'
                         f'我这边是 {mine["within_5"] if mine else "—"}%。'),
                'basis': (f'对方有 {peer["opportunities"]:,} 次接话机会，其中 {peer["censored"]:,} 次'
                          f'在 12 小时内没有下文；中位等待 {wait}，'
                          f'5 / 30 分钟内接上的比例为 {peer["within_5"]}% / {peer["within_30"]}%。'),
            })
            lines.append(
                f'换人接话时，对方的中位等待是 {wait}，5 分钟内接上的概率是 {peer["within_5"]}%；'
                + (f'我这边中位等待 {_minute(mine["median_min"])}，' if mine and mine.get('median_min') is not None else '')
                + f'5 分钟内接上的概率是 {mine["within_5"] if mine else "—"}%。'
            )
        else:
            items.append({
                'key': 'reply', 'kicker': 'REPLY LATENCY',
                'title': '对方的回复等待',
                'value': '> 观测窗口',
                'hint': f'观察期内没有降到一半；5 分钟内接上的概率是 {peer["within_5"]}%。',
                'basis': f'对方有 {peer["opportunities"]:,} 次接话机会，等待分布没有跨过 50%。',
            })
            lines.append(f'对方的回复等待在观察期内没有降到一半；5 分钟内接上的概率是 {peer["within_5"]}%。')

    if hourly:
        peak = max(hourly, key=lambda row: row['me'] + row['peer'])
        total = max(1, peak['me'] + peak['peer'])
        share = 100 * total / max(1, meta['messages'])
        items.append({
            'key': 'peak', 'kicker': 'PEAK HOUR',
            'title': '你们最常出现的时间',
            'value': f'{peak["hour"]:02d}:00',
            'hint': f'这个小时占全部消息的 {share:.1f}%；我 {peak["me"]} 条，对方 {peak["peer"]} 条。',
            'basis': (f'把全部消息按发送小时的北京时间汇总，{peak["hour"]} 点合计 {total} 条，'
                      f'是 24 个小时里最多的一个；双方各自的峰值时段见 H5。'),
        })
        lines.append(f'你们最常在 {peak["hour"]} 点出现，这一个小时占全部消息的 {share:.1f}%。')

    top = (keyword.get('top') or [None])[0]
    if top:
        items.append({
            'key': 'words', 'kicker': 'MOST SAID',
            'title': f'出现最多的词：“{top["word"]}”',
            'value': f'{top["count"]:,} 次',
            'hint': f'出现在 {top.get("messages", 0):,} 条消息里；我 {top.get("me", 0):,} 次，对方 {top.get("peer", 0):,} 次。',
            'basis': ('去掉停用词后的词频统计；分词会漏掉谐音、缩写和单字，'
                      '词频只说明说了什么，不代表情绪。'),
        })
        lines.append(f'去掉常用虚词后，出现最多的是“{top["word"]}”，共 {top["count"]:,} 次。')

    session = sessions.get(30)
    if session:
        lines.append(
            f'把“超过 30 分钟没说话”当作一段对话结束，一段对话通常持续 {session["median_minutes"]} 分钟，'
            f'中间有 {session["median_messages"]} 条消息、{session["median_turns"]} 个来回。'
        )
    return {'items': items, 'lines': lines}
