"""Everyday descriptions of observable activity in a two-person conversation."""
from __future__ import annotations

from itertools import pairwise
from math import ceil

HALF_HOUR = 30 * 60
MOBILE_FORMAT = 'chat-journal-timing-v1'
MAX_MOBILE_MESSAGES = 250_000


def timing_rows(frame) -> list[tuple[int, int]]:
    return [(int(timestamp), int(sender == '对方'))
            for timestamp, sender in zip(frame.ts, frame.sender)]


def takeaways(rows: list[tuple[int, int]], peer: str) -> list[dict[str, str]]:
    starts = [0, 0]
    opportunities = [0, 0]
    timely = [0, 0]
    for (previous_time, previous), (timestamp, side) in pairwise(rows):
        gap = timestamp - previous_time
        if gap > HALF_HOUR:
            starts[side] += 1
        if side != previous:
            opportunities[side] += 1
            timely[side] += gap <= HALF_HOUR

    names = ('我', peer if peer and peer != '我' else '对方')
    start_sample = sum(starts)
    if start_sample < 4:
        opening = '目前还看不出谁更常先开口'
    elif abs(starts[0] - starts[1]) >= max(2, ceil(start_sample / 10)):
        opening = f'{names[int(starts[1] > starts[0])]}更常主动开口'
    else:
        opening = '双方主动开口的次数接近'

    if min(opportunities) < 5:
        reply = '目前还看不出谁接话更及时'
    else:
        # Integer comparison keeps exactly ten percentage points at the threshold.
        gap = timely[0] * opportunities[1] - timely[1] * opportunities[0]
        if 10 * abs(gap) >= opportunities[0] * opportunities[1]:
            reply = f'{names[int(gap < 0)]}回应更及时'
        else:
            reply = '双方接话的及时程度接近'

    return [
        {'label': '谁更主动', 'title': opening,
         'basis': f'间隔超过半小时后，我先开口 {starts[0]} 次，{names[1]}先开口 {starts[1]} 次。'},
        {'label': '谁接话更及时', 'title': reply,
         'basis': f'换人接话时，半小时内接上的次数为我 {timely[0]}/{opportunities[0]}、'
                  f'{names[1]} {timely[1]}/{opportunities[1]}。'},
    ]
