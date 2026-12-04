"""Build one self-contained HTML file from an analysis bundle."""
from __future__ import annotations

import base64
import json
from html import escape
from pathlib import Path

from . import words

STATIC = Path(__file__).with_name('static')

# 报告里可勾选的章节，键名同时用于 DOM id（appendix 例外）
SECTIONS = [
    ('summary', '互动结论'),
    ('overview', '消息总览'),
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
WEB_DEFAULT_SECTIONS = ['summary']


def normalise(keys: list[str] | str | None) -> list[str]:
    if keys is None:
        return list(DEFAULT_SECTIONS)
    if isinstance(keys, str):
        keys = [part.strip() for part in keys.split(',') if part.strip()]
    wanted = [key for key in keys if key in SECTION_IDS]
    return wanted or list(DEFAULT_SECTIONS)


def summary_html(bundle: dict) -> str:
    meta = bundle['meta']
    cards = ''.join(
        f'<article><p>{escape(item["label"])}</p><h2>{escape(item["title"])}</h2>'
        f'<details><summary>查看依据</summary><p>{escape(item["basis"])}</p></details></article>'
        for item in bundle['takeaways']
    )
    scope = escape(f'{meta["contact"]} · {meta["first"][:10]} 至 {meta["last"][:10]}')
    return f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>聊天记录报告</title>
<style>
body {{ margin:40px auto; padding:0 18px; max-width:720px; font:16px/1.65 system-ui,sans-serif; color:#283932; background:#f7f6f0; }}
article {{ padding:14px 18px; margin:12px 0; border:1px solid #d8ded6; border-radius:14px; background:#fffefa; break-inside:avoid; }}
p,h1,h2 {{ margin:0 0 8px; }}
summary, button {{ cursor:pointer; }}
summary {{ color:#4f6960; }}
button {{ font:inherit; padding:6px 12px; margin-top:12px; }}
@media print {{ body {{ background:white; }} button {{ display:none; }} }}
</style>
<main><h1>聊天记录报告</h1><p>{scope}</p>{cards}
<p>这些结论描述开口和接话的习惯，依据是消息时间。</p>
<button type="button" onclick="window.print()">打印 / 保存为 PDF</button></main>
</html>'''


def build_html(bundle: dict, sections: list[str] | str | None = None, clouds: dict | None = None) -> str:
    keys = normalise(sections)
    if keys == ['summary']:
        return summary_html(bundle)
    payload = {key: value for key, value in bundle.items() if key != 'frame'}
    if clouds is None:
        clouds = {}
        if 'words' in keys and bundle['words']['top']:
            try:
                png = words.cloud(bundle['frame'])
            except ValueError:
                pass  # Counts remain available when the cloud has no usable font or tokens.
            else:
                clouds['全部'] = 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    css = (STATIC / 'style.css').read_text(encoding='utf-8')
    echarts = (STATIC / 'echarts.min.js').read_text(encoding='utf-8')
    app = (STATIC / 'app.js').read_text(encoding='utf-8')
    data = json.dumps({'data': payload, 'clouds': clouds}, ensure_ascii=False, allow_nan=False)
    data_script = (
        'window.__INSIGHT__=' + data + ';'
        + 'window.__REPORT_SECTIONS__=' + json.dumps(keys, ensure_ascii=False) + ';'
    ).replace('</', '<\\/')
    html = html.replace('<link rel="stylesheet" href="/style.css">', f'<style>{css}</style>')
    html = html.replace('<script src="/echarts.min.js"></script>', f'<script>{echarts}</script>')
    html = html.replace('<script src="/app.js"></script>',
                        f'<script>{data_script}</script><script>{app.replace("</", "<\\/")}</script>')
    return html
