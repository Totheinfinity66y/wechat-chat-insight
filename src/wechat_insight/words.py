"""Chinese keyword frequency and word clouds. Text never leaves this process."""
from __future__ import annotations

import io
import math
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

import warnings

with warnings.catch_warnings():
    # jieba 0.42 still ships Python 2-era regexes; Python 3.12+ flags them as
    # SyntaxWarning while compiling on first launch, which alarms end users.
    warnings.filterwarnings("ignore", category=SyntaxWarning)
    import jieba

import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from PIL import Image, ImageDraw, ImageFont
from scipy.special import ndtr
from wordcloud import WordCloud

EMOJI = re.compile(r'\[[^\[\]]{1,6}\]')
URL = re.compile(r'https?://\S+|www\.\S+')
TOKEN = re.compile(r'[\u4e00-\u9fff]{2,}|[A-Za-z]{2,}')

STOP = set('''
可以 没有 就是 不是 这个 什么 一个 怎么 我们 时候 一下 真的 还是 然后 这么 自己 其实 哪里
不过 的话 但是 有点 因为 那个 这样 还有 一点 应该 如果 这种 那种 不能 不会 不要 现在 出来
知道 需要 觉得 看看 已经 可能 一样 那么 只是 那样 之后 之前 以后 以前 怎么样 为什么
什么时候 是不是 有没有 能不能 要不要 会不会 对不对 好不好 行不行
我 你 他 她 它 咱 您 你们 他们 她们 咱们 大家 别人 人家
的 地 得 了 着 过 吗 呢 吧 啊 呀 啦 嘛 哦 哇 嗯 呃 唉 诶 哎 喂 哈 嘿 呵 嘻 喔 噢 咯 嘞 喽
是 在 有 和 与 及 或 而 且 就 都 也 还 又 再 才 只 更 很 太 最 挺 蛮 比较 非常 特别 十分
不 没 别 莫 勿 未 无 非 否
把 被 让 给 向 往 从 到 对 跟 同 与 为 以 于 由 按 照 据 依 靠 用 拿 将 关于 对于 至于
这 那 哪 谁 何 每 各 某 本 该 此 彼 其 之 所 者
一些 一种 一起 一直 一定 一般 一边 一次 一切 一旦 一同 一向
曾经 正在 将要 立刻 刚刚 刚才 总是 经常 常常 有时 偶尔 从来 始终 仍然 依然
所以 可是 然而 并且 或者 虽然 尽管 即使 除非 只要 只有
于是 因此 接着 随后 最后 首先 其次 另外 此外 同时 例如 比如 包括 以及 之类
说 讲 做 干 搞 弄 来 去 上 下 进 出 回 好 行 成 完 开 关 走 坐 站 想 要 会 能 敢 肯
这个 那个 哪个 这些 那些 哪些 这里 那里 哪里 这边 那边 怎样
如何 多少 几个
时间 时候 今天 明天 昨天 后天 前天 早上 上午 中午 下午 晚上 夜里 凌晨 半夜
感觉 知道 认为 以为 打算 准备 开始 继续 结束 完成 需要 必须 能够 可能
真的 确实 实在 的确 当然 显然 也许 大概 或许 似乎 好像
嘿嘿 嘻嘻 呵呵 哇哇 天哪 我去 我靠 emm
不想 不用 不好意思 一会 一会儿 直接 事情 问题 东西 地方 很多 最好 主要 收到 放心 打扰 表情
请问 听不懂 看到 看着 记得 起来 原来 肯定 反正 不然 不到 等等 两个 我会 有人 这次 下次 再说
回去 发现 真是 不好 干嘛 啥时候 为啥 有空 旁边 好好 早点 分钟 几点 本来 而且 并且
尽管 即使 除非 否则 居然 竟然 难道 到底 究竟 不管 无论 不如 不妨
'''.split())

JOURNAL = LinearSegmentedColormap.from_list(
    'journal', ['#557c73', '#7f9e94', '#b79b70', '#ad6879', '#8d756c', '#453d37'])

FONT_CANDIDATES = [
    'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyhbd.ttc', 'C:/Windows/Fonts/simhei.ttf',
    '/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/STHeiti Medium.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf',
]


def font_path() -> str | None:
    override = os.environ.get('WECHAT_INSIGHT_FONT')
    if override and Path(override).is_file():
        return override
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


def decode(value) -> str:
    from zstandard import ZstdDecompressor
    if isinstance(value, bytes):
        try:
            return ZstdDecompressor().decompress(value, max_output_size=2_000_000).decode('utf-8')
        except Exception:
            return ''
    return value or ''


def _blocked_words(blocked) -> set[str]:
    return {unicodedata.normalize('NFKC', str(word)).casefold() for word in (blocked or ()) if str(word).strip()}


def _is_blocked(token: str, blocked: set[str]) -> bool:
    """Exact match, or a 2+ character sensitive word appearing inside the token."""
    value = unicodedata.normalize('NFKC', token).casefold()
    return any(value == word or (len(word) >= 2 and word in value) for word in blocked)


def tokens(text: str, blocked: set[str] | None = None) -> list[str]:
    clean = URL.sub(' ', EMOJI.sub(' ', unicodedata.normalize('NFKC', text)))
    excluded = _blocked_words(blocked)
    return [item for item in (token.strip() for token in jieba.lcut(clean, HMM=False))
            if TOKEN.fullmatch(item) and item.lower() not in STOP and not _is_blocked(item, excluded)]


def corpus(frame: pd.DataFrame) -> pd.DataFrame:
    text = frame[frame.kind.eq(1)].copy()
    text['body'] = text.body.map(decode)
    text['text'] = text.body.map(lambda value: unicodedata.normalize('NFKC', value or ''))
    text = text[text.text.str.strip().ne('')]
    noise = text.text.str.contains('通过了你的朋友验证请求|以上是打招呼', regex=True)
    text = text[~noise]
    text['month'] = text.date.dt.strftime('%Y-%m')
    return text


def count(rows: list[tuple[str, str]], exclude=None) -> dict:
    """rows: (sender, text) pairs -> token, per-person and phrase counters.

    ``exclude`` removes tokens that equal or contain any sensitive word, so a
    word cloud can be built without ever counting them.
    """
    blocked = _blocked_words(exclude)
    overall, mine, theirs, emoji, phrases = Counter(), Counter(), Counter(), Counter(), Counter()
    for sender, text in rows:
        for mark in EMOJI.findall(text):
            emoji[mark] += 1
        parts = tokens(text, blocked)
        if not parts:
            continue
        overall.update(parts)
        (mine if sender == '我' else theirs).update(parts)
        phrases.update(' '.join(pair) for pair in zip(parts, parts[1:]) if pair[0] != pair[1])
    return {'overall': overall, 'me': mine, 'peer': theirs, 'emoji': emoji, 'phrases': phrases}


def log_odds(mine: Counter, theirs: Counter, n_me: int, n_peer: int, minimum: int = 3,
             stats: dict | None = None) -> list[dict]:
    """Monroe et al. (2008) log-odds ratio with an informative Dirichlet prior.

    Returns the words whose relative frequency differs most between speakers,
    with a two-sided z score and a Benjamini–Hochberg adjusted q value.
    """
    vocabulary = set(mine) | set(theirs)
    if not vocabulary or n_me <= 0 or n_peer <= 0:
        return []
    alpha = 0.5
    alpha_0 = alpha * len(vocabulary)
    rows, pvalues = [], []
    for word in vocabulary:
        y1, y2 = int(mine[word]), int(theirs[word])
        if y1 + y2 < minimum:
            continue
        left = (y1 + alpha) / max(1e-9, n_me + alpha_0 - y1 - alpha)
        right = (y2 + alpha) / max(1e-9, n_peer + alpha_0 - y2 - alpha)
        sigma = math.sqrt(1 / (y1 + alpha) + 1 / (y2 + alpha))
        z = (math.log(left) - math.log(right)) / sigma
        rows.append({'word': word, 'me': y1, 'peer': y2,
                     'delta': round(math.log(left) - math.log(right), 4), 'z': round(float(z), 3)})
        pvalues.append(float(2 * ndtr(-abs(z))))
    if not rows:
        if stats is not None:
            stats['tested'] = 0
        return []
    order = sorted(range(len(rows)), key=lambda index: pvalues[index])
    qvalues, running, total = [1.0] * len(rows), 1.0, len(rows)
    if stats is not None:
        stats['tested'] = total
    for rank in range(total - 1, -1, -1):
        index = order[rank]
        running = min(running, pvalues[index] * total / (rank + 1))
        qvalues[index] = running
    for row, value in zip(rows, qvalues):
        row['q'] = round(float(min(1.0, value)), 5)
    return sorted(rows, key=lambda row: -abs(row['z']))[:40]


def analyse(frame: pd.DataFrame, top: int = 30) -> dict:
    text = corpus(frame)
    if text.empty:
        return {'messages': 0, 'tokens': 0, 'vocabulary': 0, 'top': [], 'months': [], 'log_odds': [],
                'log_odds_tested': 0,
                'tokens_me': 0, 'tokens_peer': 0,
                'per_month': {}, 'emoji': [], 'emoji_total': 0, 'phrases': []}
    whole = count(list(zip(text.sender, text.text)))
    hit = Counter()
    for value in text.text:
        hit.update(set(tokens(value)))
    total_tokens = sum(whole['overall'].values()) or 1
    top_rows = [{'word': word, 'count': n, 'messages': int(hit[word]),
                 'me': int(whole['me'][word]), 'peer': int(whole['peer'][word]),
                 'share': round(100 * n / total_tokens, 2)}
                for word, n in whole['overall'].most_common(top)]
    per_month, month_rows = {}, text.groupby('month')
    for month, part in month_rows:
        counts = count(list(zip(part.sender, part.text)))
        per_month[month] = {
            'messages': int(len(part)),
            'tokens': int(sum(counts['overall'].values())),
            'top': [{'word': word, 'count': n} for word, n in counts['overall'].most_common(12)],
            'me': [{'word': word, 'count': n} for word, n in counts['me'].most_common(8)],
            'peer': [{'word': word, 'count': n} for word, n in counts['peer'].most_common(8)],
        }
    odds_stats: dict = {}
    return {'messages': int(len(text)), 'tokens': int(total_tokens), 'vocabulary': int(len(whole['overall'])),
            'tokens_me': int(sum(whole['me'].values())), 'tokens_peer': int(sum(whole['peer'].values())),
            'log_odds': log_odds(whole['me'], whole['peer'],
                                 int(sum(whole['me'].values())), int(sum(whole['peer'].values())),
                                 stats=odds_stats),
            'log_odds_tested': odds_stats.get('tested', 0),
            'top': top_rows, 'months': sorted(per_month), 'per_month': per_month,
            'emoji': [{'name': name, 'count': n} for name, n in whole['emoji'].most_common(12)],
            'emoji_total': int(sum(whole['emoji'].values())),
            'phrases': [{'phrase': phrase, 'count': n} for phrase, n in whole['phrases'].most_common(15)]}


def _placeholder_png(text: str, width: int = 1200, height: int = 720) -> bytes:
    font = font_path()
    if not font:
        raise ValueError('未找到中文字体，请设置环境变量 WECHAT_INSIGHT_FONT 指向一个中文字体文件。')
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    face = ImageFont.truetype(font, 40)
    box = draw.textbbox((0, 0), text, font=face)
    x = max(0, (width - (box[2] - box[0])) // 2)
    y = max(0, (height - (box[3] - box[1])) // 2)
    draw.text((x, y), text, fill='#676b62', font=face)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue()


def cloud(frame: pd.DataFrame, month: str = 'all', who: str = 'all', limit: int = 140,
          exclude=None) -> bytes:
    text = corpus(frame)
    if month != 'all':
        text = text[text.month.eq(month)]
    if who != 'all':
        text = text[text.sender.eq(who)]
    counts = count(list(zip(text.sender, text.text)), exclude=exclude)['overall']
    if not counts:
        if exclude:
            # Never fall back to the unfiltered counts: an empty filtered set stays empty.
            return _placeholder_png('已脱敏：词云未导出')
        raise ValueError('所选范围内没有可用的文本词频。')
    font = font_path()
    if not font:
        raise ValueError('未找到中文字体，请设置环境变量 WECHAT_INSIGHT_FONT 指向一个中文字体文件。')
    colormap = 'Blues' if who == '我' else 'Oranges' if who == '对方' else JOURNAL
    canvas = WordCloud(font_path=font, width=1200, height=720, background_color='white',
                       max_words=min(limit, 110), prefer_horizontal=0.9, relative_scaling=0.45,
                       min_font_size=14, margin=5, random_state=7, colormap=colormap)
    canvas.generate_from_frequencies(dict(counts.most_common(limit)))
    buffer = io.BytesIO()
    canvas.to_image().save(buffer, format='PNG')
    return buffer.getvalue()
