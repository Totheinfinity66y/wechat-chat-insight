"""Command line entry points: contacts, serve, export."""
from __future__ import annotations

import argparse
import base64
import csv
import json
import sys
import threading
import webbrowser
from pathlib import Path

from . import analysis, conclusions, sample, words
from .config import load_profile
from .server import STATIC, State, serve
from .source import SourceError


def _profile(args):
    return load_profile(getattr(args, 'profile', None))


def cmd_contacts(args) -> int:
    if args.demo:
        items = sample.contacts()
    else:
        from .source import Source
        items = Source(_profile(args)).contacts()
    query = (args.query or '').strip()
    if query:
        items = [item for item in items if query in item['label'] or query in item['nickname']]
    for item in items[:args.limit]:
        nickname = f"（昵称 {item['nickname']}）" if item['nickname'] and item['nickname'] != item['label'] else ''
        print(f"{item['label']}{nickname}\t{item['wxid']}")
    print(f'\n共 {len(items)} 个匹配联系人。', file=sys.stderr)
    return 0


def cmd_serve(args) -> int:
    profile = None if args.demo else _profile(args)
    httpd = serve(profile=profile, demo=args.demo, host=args.host, port=args.port)
    from urllib.parse import urlencode
    params = {}
    if args.contact:
        params['contact'] = args.contact
    if args.start:
        params['start'] = args.start
    if args.end:
        params['end'] = args.end
    url = f'http://{args.host}:{args.port}/' + (f'?{urlencode(params)}' if params else '')
    print(f'服务已启动：{url}')
    print('按 Ctrl+C 结束。数据只在本机读取。')
    if args.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\n已停止。')
    finally:
        httpd.server_close()
    return 0


def _csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def cmd_export(args) -> int:
    profile = None if args.demo else _profile(args)
    state = State(profile=profile, demo=args.demo)
    bundle = state.bundle(args.contact, args.start, args.end)
    payload = {key: value for key, value in bundle.items() if key != 'frame'}

    clouds = {}
    for key, month, who in [('全部', 'all', 'all'), ('我', 'all', '我'), ('对方', 'all', '对方')]:
        data = words.cloud(bundle['frame'], month=month, who=who)
        clouds[key] = 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')
    for month in bundle['words']['months']:
        data = words.cloud(bundle['frame'], month=month, who='all')
        clouds[month] = 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    css = (STATIC / 'style.css').read_text(encoding='utf-8')
    echarts = (STATIC / 'echarts.min.js').read_text(encoding='utf-8')
    app = (STATIC / 'app.js').read_text(encoding='utf-8')
    data_script = 'window.__INSIGHT__=' + json.dumps({'data': payload, 'clouds': clouds}, ensure_ascii=False) + ';'
    data_script = data_script.replace('</', '<\\/')
    html = html.replace('<link rel="stylesheet" href="/style.css">', f'<style>{css}</style>')
    html = html.replace('<script src="/echarts.min.js"></script>', f'<script>{echarts}</script>')
    html = html.replace('<script src="/app.js"></script>',
                        f'<script>{data_script}</script><script>{app.replace("</", "<\\/")}</script>')
    target = out / '聊天洞察报告.html'
    target.write_text(html, encoding='utf-8')

    serializable = json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    (out / 'analysis.json').write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding='utf-8')
    _csv(out / '日统计.csv', bundle['daily'], ['date', 'total', 'me', 'peer', 'system', 'text', 'ma7'])
    _csv(out / '月统计.csv', bundle['monthly'],
         ['month', 'total', 'me', 'peer', 'text', 'active_days', 'calendar_days', 'avg_active', 'avg_day',
          'peak_date', 'peak_total', 'top5_share'])
    _csv(out / '词频.csv', bundle['words']['top'], ['word', 'count', 'messages', 'me', 'peer', 'share'])
    print(f'已导出：{target}')
    print(f'附带：analysis.json、日统计.csv、月统计.csv、词频.csv（{out}）')
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='wechat-insight', description='把一段微信聊天记录变成可核对的行为与用词分析。')
    parser.add_argument('--profile', help='微信密钥与配置目录，默认 ~/.wechat-cli')
    parser.add_argument('--demo', action='store_true', help='使用内置合成数据，不读取任何真实记录')
    sub = parser.add_subparsers(dest='command', required=True)

    # 允许 --demo / --profile 写在子命令后面，且不覆盖全局值
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--profile', default=argparse.SUPPRESS, help='微信密钥与配置目录，默认 ~/.wechat-cli')
    common.add_argument('--demo', action='store_true', default=argparse.SUPPRESS, help='使用内置合成数据，不读取任何真实记录')

    contacts = sub.add_parser('contacts', parents=[common], help='列出可分析的联系人')
    contacts.add_argument('-q', '--query', help='按备注名或昵称过滤')
    contacts.add_argument('--limit', type=int, default=50)
    contacts.set_defaults(func=cmd_contacts)

    server = sub.add_parser('serve', parents=[common], help='启动本地网页分析工具')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=8770)
    server.add_argument('--contact', help='启动后自动分析的联系人')
    server.add_argument('--start', help='自动分析时的开始日期，如 2026-10-01')
    server.add_argument('--end', help='自动分析时的结束日期，如 2026-12-03')
    server.add_argument('--open', action='store_true', help='启动后自动打开浏览器')
    server.set_defaults(func=cmd_serve)

    export = sub.add_parser('export', parents=[common], help='导出自包含的离线 HTML 报告')
    export.add_argument('--contact', required=True)
    export.add_argument('--out', default='report')
    export.add_argument('--start')
    export.add_argument('--end')
    export.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (SourceError, FileNotFoundError, ValueError) as error:
        print(f'错误：{error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
