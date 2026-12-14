"""Synthetic conversation so the dashboard can be tried without any real data."""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

PHRASES = [
    '今天上课好累', '晚饭吃了吗', '在图书馆复习', '晚安', '早点睡', '我刚下课', '明天几点碰头',
    '这个排练还要再来一遍', '你那边下雨了吗', '照片拍得好好看', '谢谢你今天帮我', '没事的',
    '食堂新开的窗口不错', '周末一起去看电影吧', '我有点紧张', '加油加油', '哈哈哈哈',
    '今天老师讲得挺快', '记得带伞', '我到宿舍了', '刚跑完步', '这个题不会做', '复习到几点',
    '明天早上八点的课', '西瓜好吃', '你睡了吗', '刚刚看到一只猫', '拍照给你看', '辛苦了',
    '我马上到', '路上小心', '今天心情不错', '有点困了', '再聊一会儿', '我先去洗澡',
]


def frame(days: int = 110, seed: int = 11, end: datetime | None = None) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    last = pd.Timestamp(end or datetime.now()).normalize()
    start = last - pd.Timedelta(days=days - 1)
    rows = []
    for offset in range(days):
        day = start + pd.Timedelta(days=offset)
        progress = offset / max(1, days - 1)
        active = rng.random() < (0.25 + 0.55 * progress)
        if not active:
            continue
        count = int(rng.gamma(2.0 + 3 * progress, 6.0 + 6 * progress)) + 1
        base = day.tz_localize('Asia/Shanghai')
        for index in range(count):
            hour = int(rng.choice([9, 10, 12, 13, 15, 19, 21, 22, 23, 23], p=[.06, .08, .08, .08, .08, .1, .12, .14, .13, .13]))
            moment = base + pd.Timedelta(hours=hour, minutes=int(rng.integers(0, 60)), seconds=int(rng.integers(0, 60)))
            sender = '我' if rng.random() < 0.5 else '对方'
            rows.append({'ts': int(moment.timestamp()), 'dt': moment, 'sender': sender, 'kind': 1,
                         'body': PHRASES[int(rng.integers(0, len(PHRASES)))], 'local': len(rows) + 1,
                         'sort': index})
    data = pd.DataFrame(rows).sort_values('ts').reset_index(drop=True)
    data['sort'] = range(len(data))
    data['local'] = range(1, len(data) + 1)
    return data


DEMO_CONTACTS = [
    {'wxid': 'demo_contact', 'remark': '演示好友', 'nickname': '演示好友', 'label': '演示好友', 'seed': 11},
    {'wxid': 'demo_peer_1', 'remark': '小林', 'nickname': '小林', 'label': '小林', 'seed': 21},
    {'wxid': 'demo_peer_2', 'remark': '阿岚', 'nickname': '阿岚', 'label': '阿岚', 'seed': 22},
    {'wxid': 'demo_peer_3', 'remark': '小周', 'nickname': '小周', 'label': '小周', 'seed': 23},
    {'wxid': 'demo_elder_1', 'remark': '王姨', 'nickname': '王姨', 'label': '王姨', 'seed': 31},
    {'wxid': 'demo_elder_2', 'remark': '李叔', 'nickname': '李叔', 'label': '李叔', 'seed': 32},
    {'wxid': 'demo_elder_3', 'remark': '陈伯', 'nickname': '陈伯', 'label': '陈伯', 'seed': 33},
]


def contacts() -> list[dict]:
    return [{key: value for key, value in item.items() if key != 'seed'} for item in DEMO_CONTACTS]


def demo_conversation(contact: str):
    """Return (contact dict, synthetic frame) for a demo label / nickname / wxid."""
    for item in DEMO_CONTACTS:
        if contact in (item['wxid'], item['label'], item['nickname']):
            return item, frame(seed=item['seed'])
    return None, None
