"""Build one self-contained HTML file from an analysis bundle."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from . import words

STATIC = Path(__file__).with_name('static')

# 报告里可勾选的章节，键名同时用于 DOM id（appendix 例外）
SECTIONS = [
    ('overview', '总览：聊了多少、谁多谁少'),
    ('daily', '时间轨迹：哪天聊得多'),
    ('calendar', '日历：连续活跃与空档'),
    ('monthly', '每月变化'),
    ('peaks', '最热闹的几天'),
    ('response', '回消息速度与谁先开口'),
    ('sessions', '一段对话的开始与维持'),
    ('circadian', '作息默契度'),
    ('landscape', '这段时间的状态变化'),
    ('words', '常用词与词云'),
    ('appendix', '统计明细（含语言相似度、随机性检验）'),
]
SECTION_IDS = {key: ('appendix' if key == 'appendix' else f'sec-{key}') for key, _ in SECTIONS}
DEFAULT_SECTIONS = [key for key, _ in SECTIONS]


def normalise(keys: list[str] | str | None) -> list[str]:
    if keys is None:
        return list(DEFAULT_SECTIONS)
    if isinstance(keys, str):
        keys = [part.strip() for part in keys.split(',') if part.strip()]
    wanted = [key for key in keys if key in SECTION_IDS]
    return wanted or list(DEFAULT_SECTIONS)


def clouds_for(frame) -> dict:
    out = {}
    for label, month, who in [('全部', 'all', 'all'), ('我', 'all', '我'), ('对方', 'all', '对方')]:
        data = words.cloud(frame, month=month, who=who)
        out[label] = 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')
    for month in sorted(frame.date.dt.strftime('%Y-%m').unique()):
        data = words.cloud(frame, month=month, who='all')
        out[month] = 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')
    return out


def build_html(bundle: dict, sections: list[str] | str | None = None, clouds: dict | None = None) -> str:
    keys = normalise(sections)
    payload = {key: value for key, value in bundle.items() if key != 'frame'}
    clouds = clouds or clouds_for(bundle['frame'])
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    css = (STATIC / 'style.css').read_text(encoding='utf-8')
    echarts = (STATIC / 'echarts.min.js').read_text(encoding='utf-8')
    app = (STATIC / 'app.js').read_text(encoding='utf-8')
    data = json.dumps({'data': payload, 'clouds': clouds}, ensure_ascii=False)
    data_script = (
        'window.__INSIGHT__=' + data + ';'
        + 'window.__REPORT_SECTIONS__=' + json.dumps(keys, ensure_ascii=False) + ';'
    ).replace('</', '<\\/')
    html = html.replace('<link rel="stylesheet" href="/style.css">', f'<style>{css}</style>')
    html = html.replace('<script src="/echarts.min.js"></script>', f'<script>{echarts}</script>')
    html = html.replace('<script src="/app.js"></script>',
                        f'<script>{data_script}</script><script>{app.replace("</", "<\\/")}</script>')
    return html
