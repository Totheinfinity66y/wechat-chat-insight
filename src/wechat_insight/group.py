"""Grouped, privacy-first case export for course data collection."""
from __future__ import annotations

import csv
import io
import json
import statistics
import zipfile
from datetime import datetime

from . import __version__, analysis, privacy
from .source import SourceError

CASE_COLUMNS = [
    'group', 'case_id', 'messages_total', 'me_messages', 'peer_messages', 'me_share_pct',
    'observed_days', 'active_days', 'active_share_pct', 'median_gap_min',
    'reply_me_5_pct', 'reply_peer_5_pct', 'reply_me_30_pct', 'reply_peer_30_pct',
    'reply_me_opportunities', 'reply_peer_opportunities', 'sessions_30',
    'median_session_min', 'balance_index',
]

GROUP_COLUMNS = [
    'group', 'n', 'metric', 'mean', 'sd', 'median', 'min', 'max',
    'pooled_k', 'pooled_n', 'pooled_pct', 'ci_low', 'ci_high', 'definition',
]

METRICS = [
    ('messages_total', '消息总数（条）', '所选日期范围内可归属发送方的消息条数。'),
    ('me_messages', '我方消息数（条）', '发送方为“我”的消息条数。'),
    ('peer_messages', '对方消息数（条）', '发送方为“对方”的消息条数。'),
    ('me_share_pct', '我方消息占比（%）', 'me_messages ÷ messages_total × 100。'),
    ('observed_days', '观测自然日（天）', '从范围内首条到末条消息覆盖的自然日数。'),
    ('active_days', '活跃日（天）', '至少有一条消息的自然日数。'),
    ('active_share_pct', '活跃日占比（%）', 'active_days ÷ observed_days × 100。'),
    ('median_gap_min', '相邻消息间隔中位数（分钟）', '范围内相邻两条消息时间差的中位数。'),
    ('reply_me_5_pct', '我方 5 分钟内接话比例（%）', '对方发言后，我方在 5 分钟内接上的 Kaplan–Meier 比例。'),
    ('reply_peer_5_pct', '对方 5 分钟内接话比例（%）', '我方发言后，对方在 5 分钟内接上的 Kaplan–Meier 比例。'),
    ('reply_me_30_pct', '我方 30 分钟内接话比例（%）', '对方发言后，我方在 30 分钟内接上的 Kaplan–Meier 比例。'),
    ('reply_peer_30_pct', '对方 30 分钟内接话比例（%）', '我方发言后，对方在 30 分钟内接上的 Kaplan–Meier 比例。'),
    ('reply_me_opportunities', '我方接话机会数', '对方发言后、我方成为下一位发言者的次数（含 12 小时删失）。'),
    ('reply_peer_opportunities', '对方接话机会数', '我方发言后、对方成为下一位发言者的次数（含 12 小时删失）。'),
    ('sessions_30', '30 分钟会话数', '以 30 分钟为间隔阈值切分出的会话段数（去掉首尾不完整段）。'),
    ('median_session_min', '会话时长中位数（分钟）', '30 分钟阈值下会话段时长的中位数。'),
    ('balance_index', '消息量平衡指数', '1 − 2 × |me_share − 0.5|，区间 0–1，仅衡量消息量。'),
]

# metric -> (numerator key, denominator key); both are available per case.
RATIOS = {
    'me_share_pct': ('me_share_k', 'me_share_n'),
    'active_share_pct': ('active_share_k', 'active_share_n'),
    'reply_me_5_pct': ('reply_me_5_k', 'reply_me_opportunities'),
    'reply_peer_5_pct': ('reply_peer_5_k', 'reply_peer_opportunities'),
    'reply_me_30_pct': ('reply_me_30_k', 'reply_me_opportunities'),
    'reply_peer_30_pct': ('reply_peer_30_k', 'reply_peer_opportunities'),
}

FORMULAS = {
    'me_share_pct': 'me_messages / messages_total × 100',
    'active_share_pct': 'active_days / observed_days × 100',
    'reply_*_pct': 'Kaplan–Meier 估计：在阈值分钟内接话的比例；12 小时无下一条按删失',
    'median_gap_min': '相邻消息时间差的中位数（分钟）',
    'balance_index': '1 − 2 × |me_share − 0.5|',
    'pooled_pct': 'Σk / Σn × 100；区间为 Wilson 95%',
}


def _clean(values: list[str]) -> list[str]:
    seen, out = set(), []
    for value in values:
        item = (value or '').strip()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _group_name(value, default: str) -> str:
    name = ' '.join((value or '').split())
    return name[:40] or default


def _round(value, digits: int = 2):
    return None if value is None else round(float(value), digits)


def _case_state(state, wxid: str, case_id: str, group: str, start, end) -> dict:
    try:
        conversation = state.conversation(wxid)
    except SourceError as error:
        raise SourceError(f'{case_id} 无法读取，请检查联系人是否仍在列表中。') from error
    frame = analysis.prepare(conversation.frame, start, end)
    if frame.empty:
        raise SourceError(f'{case_id} 在所选日期范围内没有消息，请调整日期或换人。')
    daily = analysis.daily_series(frame)
    rhythm = analysis.rhythm(frame)
    response = {row.get('name'): row for row in analysis.response(frame).get('by_person', [])}
    sessions = {row.get('minutes'): row for row in analysis.sessions(frame).get('thresholds', [])}
    me_row, peer_row = response.get('我', {}), response.get('对方', {})
    session_30 = sessions.get(30, {})

    total = int(len(frame))
    me = int((frame.sender == '我').sum())
    peer = total - me
    observed = int(len(daily))
    active = int(sum(1 for row in daily if row['total'] > 0))
    share = me / total if total else None

    def reply_pct(person: dict, key: str):
        # No opportunities means the Kaplan–Meier estimate is undefined, not 0%.
        return person.get(key, 0.0) if int(person.get('opportunities') or 0) else ''

    row = {
        'group': group,
        'case_id': case_id,
        'messages_total': total,
        'me_messages': me,
        'peer_messages': peer,
        'me_share_pct': _round(100 * share) if share is not None else '',
        'observed_days': observed,
        'active_days': active,
        'active_share_pct': _round(100 * active / observed) if observed else '',
        'median_gap_min': rhythm.get('median_min') if rhythm.get('gaps') else '',
        'reply_me_5_pct': reply_pct(me_row, 'within_5'),
        'reply_peer_5_pct': reply_pct(peer_row, 'within_5'),
        'reply_me_30_pct': reply_pct(me_row, 'within_30'),
        'reply_peer_30_pct': reply_pct(peer_row, 'within_30'),
        'reply_me_opportunities': int(me_row.get('opportunities', 0)),
        'reply_peer_opportunities': int(peer_row.get('opportunities', 0)),
        'sessions_30': int(session_30.get('count', 0)),
        'median_session_min': (session_30.get('median_minutes') if session_30.get('count') else ''),
        'balance_index': _round(1 - 2 * abs(share - 0.5), 3) if share is not None else '',
    }
    counters = {
        'me_share_k': me,
        'me_share_n': total,
        'active_share_k': active,
        'active_share_n': observed,
        'reply_me_5_k': int(me_row.get('within_5_n', 0)),
        'reply_peer_5_k': int(peer_row.get('within_5_n', 0)),
        'reply_me_30_k': int(me_row.get('within_30_n', 0)),
        'reply_peer_30_k': int(peer_row.get('within_30_n', 0)),
        'reply_me_opportunities': int(me_row.get('opportunities', 0)),
        'reply_peer_opportunities': int(peer_row.get('opportunities', 0)),
    }
    display = conversation.remark or conversation.nickname or wxid
    incomplete = bool(getattr(conversation, 'missing_shards', None)
                      or getattr(conversation, 'failed_shards', None))
    return {'row': row, 'counters': counters, 'display': display, 'incomplete': incomplete}


def _aggregate(cases: list[dict], a_name: str, b_name: str) -> list[dict]:
    rows = []
    for group in (a_name, b_name):
        items = [case for case in cases if case['row']['group'] == group]
        for metric, _, definition in METRICS:
            values = [case['row'][metric] for case in items
                      if case['row'][metric] not in (None, '')]
            mean = round(statistics.fmean(values), 3) if values else ''
            sd = round(statistics.stdev(values), 3) if len(values) > 1 else ''
            median = round(statistics.median(values), 3) if values else ''
            row = {
                'group': group, 'n': len(values), 'metric': metric,
                'mean': mean, 'sd': sd, 'median': median,
                'min': min(values) if values else '', 'max': max(values) if values else '',
                'pooled_k': '', 'pooled_n': '', 'pooled_pct': '', 'ci_low': '', 'ci_high': '',
                'definition': definition,
            }
            if metric in RATIOS:
                numerator, denominator = RATIOS[metric]
                k = int(sum(case['counters'][numerator] for case in items))
                n = int(sum(case['counters'][denominator] for case in items))
                row['pooled_k'], row['pooled_n'] = k, n
                if n:
                    row['pooled_pct'] = round(100 * k / n, 2)
                    ci = analysis.wilson_ci(k, n)
                    if ci:
                        row['ci_low'], row['ci_high'] = ci
            rows.append(row)
    return rows


def _csv_bytes(rows: list[dict], fields: list[str]) -> bytes:
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction='ignore')
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode('utf-8-sig')


def _readme(a_name: str, b_name: str, include_names: bool, redacted: int,
            incomplete: bool = False) -> str:
    names = '包含 names.csv（姓名映射，仅保留在你自己手里）。' if include_names else '不包含姓名或 wxid；cases.csv 只有伪名。'
    incomplete_note = ('- 注意：本次导出时部分联系人的消息分库缺少密钥或无法读取，个别统计可能不完整；请重新提取密钥后重跑。\n'
                       if incomplete else '')
    return f'''Chat Journal · 分组统计导出
==============================

组别：{a_name} / {b_name}
生成时间：{datetime.now().isoformat(timespec='seconds')}
应用版本：{__version__}

文件
----
- cases.csv    每行为一个个例；列定义见 summary.json 的 columns。
- groups.csv   每个“组 × 指标”一行；mean/sd/median/min/max 由 cases.csv 逐案数据计算。
- summary.json 生成参数、组名、case_id 列表、列定义、公式与隐私设置。
- README.txt   本文件。
{f'- names.csv   可选的 case_id → 显示名映射；请勿与 cases.csv 一起交给无关第三方。' if include_names else ''}

隐私边界
--------
- 默认导出不含联系人姓名、备注、昵称、wxid 或数据库分库名；case_id 只是伪名。
- 脱敏不等于匿名化：消息量、活跃时间、回复速度等行为组合仍可能被熟悉的人推断出是谁。
- {names}
- 姓名映射若包含敏感词，会以“已脱敏”替代；本次替换 {redacted} 项。
- 本导出不包含聊天正文、词频或词云。

统计建议
--------
- 本文件只给描述统计与逐案数据，应用内不做显著性检验。
- 两组比较建议在 SPSS / R / Python 中做 Welch t 检验（方差不齐时默认选择）或 Mann–Whitney U 检验（样本小、分布偏斜时更稳妥）。
- 比例类指标可用卡方或 Fisher 精确检验；小样本时优先看 Wilson 95% 区间是否重叠。
- groups.csv 的 pooled_pct 是合并 k/n 的粗比例；逐案的 reply_*_pct 是 Kaplan–Meier 估计，两者可能略有差异，组间比较建议用逐案数据。
- 每组的 n 很小（例如 < 10）时，不要把“未显著”解读为“没有差异”。
- 同一联系人只应出现在一组；导出时已阻止 A/B 重叠。
{incomplete_note}
复算
----
- me_share_pct = me_messages / messages_total × 100
- active_share_pct = active_days / observed_days × 100
- balance_index = 1 − 2 × |me_share − 0.5|
- reply_*_pct 为 Kaplan–Meier 估计；12 小时无下一条按删失。
- pooled_pct = Σk / Σn × 100；区间为 Wilson 95%。
'''


def build_zip(state, a: list[str], b: list[str], a_name: str, b_name: str,
              start: str | None, end: str | None, include_names: bool = False,
              redact='') -> tuple[bytes, str]:
    a, b = _clean(a), _clean(b)
    if not a:
        raise ValueError('A 组至少需要选择 1 位联系人。')
    if not b:
        raise ValueError('B 组至少需要选择 1 位联系人。')
    if set(a) & set(b):
        raise ValueError('同一个联系人不能同时属于 A 组和 B 组。')
    if len(a) + len(b) > 50:
        raise ValueError('两组总人数不能超过 50 人。')
    if start and end and start > end:
        raise ValueError('开始日期不能晚于结束日期。')
    a_label, b_label = _group_name(a_name, 'A 组'), _group_name(b_name, 'B 组')
    if a_label == b_label:
        raise ValueError('A 组与 B 组请使用不同的名称。')
    redact = privacy.parse_redact(redact)

    cases, redacted = [], 0
    for group, members in ((a_label, a), (b_label, b)):
        prefix = 'A' if group == a_label else 'B'
        for index, wxid in enumerate(members, start=1):
            case_id = f'{prefix}-{index:02d}'
            case = _case_state(state, wxid, case_id, group, start, end)
            display = case['display']
            if privacy.is_sensitive(display, redact):
                display, redacted = '已脱敏', redacted + 1
            case['display'] = display
            cases.append(case)

    cases_rows = [case['row'] for case in cases]
    groups_rows = _aggregate(cases, a_label, b_label)
    incomplete = any(case.get('incomplete') for case in cases)
    summary = {
        'schema_version': 1,
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'app_version': __version__,
        'range': {'start': start or None, 'end': end or None},
        'groups': [
            {'name': a_label, 'cases': [f'A-{index:02d}' for index in range(1, len(a) + 1)]},
            {'name': b_label, 'cases': [f'B-{index:02d}' for index in range(1, len(b) + 1)]},
        ],
        'columns': [{'name': name, 'definition': definition} for name, _, definition in METRICS],
        'privacy': {'masked': True, 'names_included': bool(include_names),
                    'redacted_count': redacted},
        'formulas': FORMULAS,
        'notes': ['应用内不做显著性检验；请在两组的逐案数据上自行做 Welch t 或 Mann–Whitney。',
                  '脱敏不等于匿名化，行为组合仍可能被推断。']
                 + (['部分联系人的消息分库缺少密钥或无法读取，统计可能不完整；请重新提取密钥后重跑。']
                    if incomplete else []),
    }

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('cases.csv', _csv_bytes(cases_rows, CASE_COLUMNS))
        archive.writestr('groups.csv', _csv_bytes(groups_rows, GROUP_COLUMNS))
        archive.writestr('summary.json',
                         json.dumps(summary, ensure_ascii=False, indent=2).encode('utf-8'))
        archive.writestr('README.txt', _readme(a_label, b_label, include_names, redacted,
                                               incomplete=incomplete).encode('utf-8'))
        if include_names:
            archive.writestr('names.csv', _csv_bytes(
                [{'case_id': case['row']['case_id'], 'group': case['row']['group'],
                  'display_name': case['display']} for case in cases],
                ['case_id', 'group', 'display_name']))
    filename = datetime.now().strftime('分组统计-%Y%m%d-%H%M.zip')
    return buffer.getvalue(), filename
