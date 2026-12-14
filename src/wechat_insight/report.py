"""Build one self-contained HTML file from an analysis bundle."""
from __future__ import annotations

import base64
import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path

from . import words

STATIC = Path(__file__).with_name('static')
KATEX = STATIC / 'katex'

# 报告里可勾选的章节，键名同时用作 data-report-key
SECTIONS = [
    ('story', '数据故事与图表'),
    ('summary', '结论摘要'),
    ('overview', '总览：这段时间聊了多少'),
    ('symmetry', 'H1 · 发言量是否对等'),
    ('initiation', 'H2 · 谁更常发起对话'),
    ('response', 'H3 · 谁的回应更快'),
    ('burst', 'H4 · 聊天是否成串'),
    ('sync', 'H5 · 作息是否同步'),
    ('trend', 'H6 · 聊天量是否有趋势'),
    ('convergence', 'H7 · 说话方式是否趋同'),
    ('words', 'H8 · 双方用词是否有差异'),
    ('descriptive', '日历、峰值与词云'),
    ('appendix', '统计附录、符号表与参考文献'),
]
VALID = {key for key, _ in SECTIONS}
DEFAULT_SECTIONS = [key for key, _ in SECTIONS]
WEB_DEFAULT_SECTIONS = ['story']


def normalise(keys: list[str] | str | None) -> list[str]:
    if keys is None:
        return list(DEFAULT_SECTIONS)
    if isinstance(keys, str):
        keys = [part.strip() for part in keys.split(',') if part.strip()]
    wanted = [key for key in keys if key in VALID]
    return wanted or list(DEFAULT_SECTIONS)


@lru_cache(maxsize=1)
def katex_css() -> str:
    """KaTeX stylesheet with every woff2 font inlined, so one HTML file is enough."""
    css = (KATEX / 'katex.min.css').read_text(encoding='utf-8')

    def embed(match):
        data = base64.b64encode((KATEX / 'fonts' / match.group(1)).read_bytes()).decode('ascii')
        return f'url(data:font/woff2;base64,{data}) format("woff2")'

    return re.sub(r'url\(fonts/([A-Za-z0-9_-]+\.woff2)\) format\("woff2"\)', embed, css)


@lru_cache(maxsize=1)
def katex_js() -> str:
    return (KATEX / 'katex.min.js').read_text(encoding='utf-8')


MATH_SCRIPT = '''<script>(function(){if(!window.katex)return;document.querySelectorAll('[data-tex]').forEach(function(el){try{katex.render(el.dataset.tex,el,{displayMode:el.dataset.display==='1',throwOnError:false,strict:'ignore'});}catch(e){el.textContent=el.dataset.tex;}});})();</script>'''


def _hypothesis_cards(bundle: dict) -> str:
    items = bundle.get('hypotheses') or []
    blocks = []
    for item in items:
        decision = escape(item.get('decision', 'na'), quote=True)
        blocks.append(f'''<article class="test" data-decision="{decision}">
<p class="code">{escape(item["code"])} · {escape(item["kicker"])}</p>
<h3>{escape(item["title"])}</h3>
<div class="null"><span class="tag">H₀</span><span class="tex" data-tex="{escape(item["null_tex"], quote=True)}"></span></div>
<div class="null"><span class="tag alt">H₁</span><span class="tex" data-tex="{escape(item["alt_tex"], quote=True)}"></span></div>
<p class="meta">检验：{escape(item["test"])}<br>统计量：{escape(item["stat_text"])} · p = {escape(item["p_text"])} · 效应量 {escape(item["effect_text"])}</p>
<p class="verdict"><strong>{escape(item["verdict"])}</strong> · α = 0.05</p>
<p class="plain">{escape(item["plain"])}</p>
</article>''')
    return ''.join(blocks) if blocks else '<p>这次分析没有产生可检验的假设。</p>'


def summary_html(bundle: dict) -> str:
    meta = bundle['meta']
    masked = bool(meta.get('masked'))
    title = '聊天洞察报告-已脱敏' if masked else '聊天记录报告'
    story = bundle.get('story') or []
    if story:
        cards = ''.join(
            f'<article class="finding"><p class="kicker">{escape(item["kicker"])}</p>'
            f'<div class="value">{escape(item["value"])}</div>'
            f'<h2>{escape(item["title"])}</h2>'
            f'<p class="hint">{escape(item["hint"])}</p>'
            f'<details><summary>查看依据</summary><p>{escape(item["basis"])}</p></details></article>'
            for item in story
        )
    else:
        cards = ''.join(
            f'<article class="finding"><p class="kicker">{escape(item["label"])}</p>'
            f'<h2>{escape(item["title"])}</h2>'
            f'<details><summary>查看依据</summary><p>{escape(item["basis"])}</p></details></article>'
            for item in bundle['takeaways']
        )
    lines = ''.join(f'<p>{escape(line)}</p>' for line in bundle['conclusions'].get('story', []))
    scope = escape(f'{meta["contact"]} · {meta["first"][:10]} 至 {meta["last"][:10]}')
    if meta['first'][:10] == meta['last'][:10]:
        scope = escape(f'{meta["contact"]} · {meta["first"][:10]}')
    return f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{katex_css()}</style>
<style>
body {{ margin:48px auto; padding:0 22px; max-width:820px; font:17px/1.85 system-ui,"Microsoft YaHei","PingFang SC",sans-serif; color:#283932; background:#f7f6f0; }}
article {{ padding:16px 20px; margin:14px 0; border:1px solid #d8ded6; border-radius:16px; background:#fffefa; break-inside:avoid; }}
p,h1,h2,h3 {{ margin:0 0 10px; }}
h1 {{ font:500 34px/1.4 Georgia,"Songti SC",serif; }}
h2 {{ font:500 24px/1.5 Georgia,"Songti SC",serif; }}
h3 {{ font:500 21px/1.5 Georgia,"Songti SC",serif; margin-bottom:6px; }}
.finding .kicker, .test .code {{ font-size:12.5px; letter-spacing:.14em; color:#6c7a71; margin-bottom:4px; }}
.finding .value {{ font:600 32px/1.2 Georgia,"Songti SC",serif; color:#2f6154; margin:2px 0 6px; }}
.finding h2 {{ font-size:20px; }}
.finding .hint {{ font-size:15px; color:#5f6b64; }}
.finding p {{ font-size:16px; }}
.narrative {{ margin:24px 0 30px; }}
.narrative p {{ font-size:16.5px; }}
section {{ margin:26px 0; }}
.null {{ display:flex; gap:14px; align-items:baseline; margin:4px 0; }}
.tag {{ min-width:28px; font-size:13px; color:#6c7a71; }}
.tag.alt {{ color:#52786b; }}
.meta, .plain {{ font-size:15.5px; }}
.meta {{ color:#6c7a71; }}
.verdict {{ font-size:15px; }}
article[data-decision="reject"] .verdict strong {{ color:#2f6154; }}
article[data-decision="retain"] .verdict strong {{ color:#7a6535; }}
summary, button {{ cursor:pointer; }}
summary {{ color:#4f6960; }}
button {{ font:inherit; padding:7px 14px; margin-top:14px; }}
@media print {{ body {{ background:white; }} button {{ display:none; }} }}
</style>
<main><h1>聊天记录报告</h1><p>{scope}</p>
<section class="narrative">{lines}</section>
<section class="findings">{cards}</section>
<section><h2>统计假设检验（作为佐证）</h2>{_hypothesis_cards(bundle)}</section>
<p style="font-size:14px;color:#6c7a71">上面的数字是描述性读数：它们说明这段记录“是什么样”，不判定“是不是”。下面的检验才对随机预期给出结论，α = 0.05；随机化与置换检验使用固定种子，可复算。行为指标不代表主观亲密度或关系质量。</p>
<button type="button" onclick="window.print()">打印 / 保存为 PDF</button></main>
<script>{katex_js()}</script>{MATH_SCRIPT}
</html>'''


def build_html(bundle: dict, sections: list[str] | str | None = None, clouds: dict | None = None,
               exclude=()) -> str:
    keys = normalise(sections)
    if keys == ['summary']:
        return summary_html(bundle)
    masked = bool((bundle.get('meta') or {}).get('masked'))
    payload = {key: value for key, value in bundle.items() if key != 'frame'}
    if clouds is None:
        clouds = {}
        if 'words' in keys and bundle['words']['top']:
            try:
                if exclude:
                    png = words.cloud(bundle['frame'], exclude=exclude)
                else:
                    png = words.cloud(bundle['frame'])
            except ValueError:
                pass  # Counts remain available when the cloud has no usable font or tokens.
            else:
                clouds['全部'] = 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    if masked:
        html = re.sub(r'<title>.*?</title>', '<title>聊天洞察报告-已脱敏</title>', html, count=1)
    css = (STATIC / 'style.css').read_text(encoding='utf-8')
    echarts = (STATIC / 'echarts.min.js').read_text(encoding='utf-8')
    app = (STATIC / 'app.js').read_text(encoding='utf-8')
    data = json.dumps({'data': payload, 'clouds': clouds}, ensure_ascii=False, allow_nan=False)
    data_script = (
        'window.__INSIGHT__=' + data + ';'
        + 'window.__REPORT_SECTIONS__=' + json.dumps(keys, ensure_ascii=False) + ';'
    ).replace('</', '<\\/')
    html = html.replace('<link rel="stylesheet" href="/katex/katex.min.css">', f'<style>{katex_css()}</style>')
    html = html.replace('<link rel="stylesheet" href="/style.css">', f'<style>{css}</style>')
    html = html.replace('<script src="/katex/katex.min.js"></script>', f'<script>{katex_js()}</script>')
    html = html.replace('<script src="/echarts.min.js"></script>', f'<script>{echarts}</script>')
    html = html.replace('<script src="/app.js"></script>',
                        f'<script>{data_script}</script><script>{app.replace("</", "<\\/")}</script>')
    return html
