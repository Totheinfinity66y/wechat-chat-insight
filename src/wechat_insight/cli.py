"""Command line entry points: contacts, serve, export."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

from . import group, log, privacy, report, sample
from .config import load_profile
from .server import State, serve
from .source import SourceError


def _profile(args):
    return load_profile(getattr(args, 'profile', None))


def cmd_contacts(args) -> int:
    source = None
    if args.demo:
        items = sample.contacts()
    elif getattr(args, 'qq', False):
        from .qq_source import QQSource, load_profile
        profile = load_profile(db=getattr(args, 'qq_db', None),
                               key_file=getattr(args, 'qq_key_file', None),
                               uin=getattr(args, 'qq_uin', None))
        items = QQSource(profile).contacts()
    else:
        from .source import Source
        source = Source(_profile(args))
        items = source.contacts()
    query = (args.query or '').strip()
    if query:
        items = [item for item in items if query in item['label'] or query in item['nickname']]
    for item in items[:args.limit]:
        nickname = f"（昵称 {item['nickname']}）" if item['nickname'] and item['nickname'] != item['label'] else ''
        print(f"{item['label']}{nickname}\t{item['wxid']}")
    print(f'\n共 {len(items)} 个匹配联系人。', file=sys.stderr)
    if source is not None:
        missing = source.missing_key_shards()
        if missing:
            print(f'警告：{len(missing)} 个消息分库缺少密钥，联系人列表可能不完整：'
                  f'{"、".join(missing)}', file=sys.stderr)
    return 0


def cmd_serve(args) -> int:
    try:
        httpd = serve(profile=args.profile, demo=args.demo, host=args.host, port=args.port,
                      qq=getattr(args, 'qq', False), qq_db=getattr(args, 'qq_db', None),
                      qq_key_file=getattr(args, 'qq_key_file', None), qq_uin=getattr(args, 'qq_uin', None))
    except OSError as error:
        print(f'无法启动本地服务（{args.host}:{args.port}）：{error}', file=sys.stderr)
        return 2
    params = {}
    if args.contact:
        params['contact'] = args.contact
    if args.start:
        params['start'] = args.start
    if args.end:
        params['end'] = args.end
    port = httpd.server_address[1]
    url = f'http://{args.host}:{port}/' + (f'?{urlencode(params)}' if params else '')
    print(f'服务已启动：{url}', flush=True)
    print('按 Ctrl+C 结束。数据只在本机读取。', flush=True)
    if args.open and not getattr(args, 'no_open', False):
        def open_page():
            if not webbrowser.open(url):
                print(f'请在浏览器中打开 {url}', flush=True)

        threading.Thread(target=open_page, daemon=True).start()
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


def _state(args) -> State:
    if getattr(args, 'demo', False):
        return State(profile=None, demo=True)
    if getattr(args, 'qq', False):
        from .qq_source import QQSource, load_profile
        profile = load_profile(db=getattr(args, 'qq_db', None),
                               key_file=getattr(args, 'qq_key_file', None),
                               uin=getattr(args, 'qq_uin', None))
        return State(profile=profile, source=QQSource(profile))
    return State(profile=_profile(args))


def cmd_export(args) -> int:
    state = _state(args)
    redact = privacy.parse_redact(getattr(args, 'redact', ''))
    bundle = state.bundle(args.contact, args.start, args.end,
                          mask=getattr(args, 'mask', False), redact=redact)
    for warning in bundle.get('warnings') or []:
        print(f'警告：{warning}', file=sys.stderr)
    payload = {key: value for key, value in bundle.items() if key != 'frame'}

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    html = report.build_html(bundle, sections=args.sections, exclude=redact)
    name = '聊天洞察报告-已脱敏.html' if getattr(args, 'mask', False) else '聊天洞察报告.html'
    target = out / name
    target.write_text(html, encoding='utf-8')

    serializable = json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    (out / 'analysis.json').write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding='utf-8')
    _csv(out / '日统计.csv', bundle['daily'], ['date', 'total', 'me', 'peer', 'system', 'text', 'ma7', 'ma7_n'])
    _csv(out / '月统计.csv', bundle['monthly'],
         ['month', 'total', 'me', 'peer', 'text', 'active_days', 'calendar_days', 'month_days', 'partial',
          'avg_active', 'avg_day', 'peak_date', 'peak_total', 'top5_share'])
    _csv(out / '词频.csv', bundle['words']['top'], ['word', 'count', 'messages', 'me', 'peer', 'share'])
    print(f'已导出：{target}')
    print(f'包含章节：{", ".join(report.normalise(args.sections))}')
    print(f'附带：analysis.json、日统计.csv、月统计.csv、词频.csv（{out}）')
    return 0


def cmd_export_group(args) -> int:
    state = _state(args)
    body, filename = group.build_zip(
        state, a=args.a, b=args.b, a_name=args.a_name, b_name=args.b_name,
        start=args.start, end=args.end, include_names=args.names,
        redact=getattr(args, 'redact', ''))
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    target = out / filename
    target.write_bytes(body)
    print(f'已导出：{target}')
    print(f'包含 cases.csv、groups.csv、summary.json、README.txt'
          + ('、names.csv' if args.names else '（无姓名映射）'))
    return 0


def cmd_qq_key(args) -> int:
    from .qq_key import extract_key, save_key
    from .qq_source import locate
    db = getattr(args, 'qq_db', None) or str(locate().db_path)
    key = extract_key(db, verify_with=getattr(args, 'verify_with', None),
                      log=lambda message: print(message, file=sys.stderr, flush=True))
    path = save_key(key)
    print(f'已提取 QQ 数据库密钥并保存到 {path}')
    return 0


def cmd_wechat_key(args) -> int:
    from .wechat_key import extract_profile
    summary = extract_profile(
        db_dir=getattr(args, 'db_dir', None),
        profile_dir=getattr(args, 'profile', None),
        log=lambda message: print(message, file=sys.stderr, flush=True),
    )
    print(summary['message'])
    print(f"密钥目录：{summary['profile']}")
    print(f"数据库目录：{summary['db_dir']}")
    return 0 if summary.get('verified') else 2


def cmd_diagnose(args) -> int:
    """Print a redacted diagnostics bundle as JSON (and optionally save it)."""
    from . import diagnostics
    payload = diagnostics.collect_diagnostics()
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    out = getattr(args, 'out', None)
    if out:
        target = Path(out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
        print(f'诊断包已保存：{target}', file=sys.stderr)
    for line in diagnostics.summary_lines(payload):
        print(line, file=sys.stderr)
    sys.stdout.write(text + '\n')
    sys.stdout.flush()
    return 0


def main(argv=None) -> int:
    log.configure_logging()
    parser = argparse.ArgumentParser(prog='wechat-insight', description='把一段聊天记录变成可核对的行为与用词分析（支持微信与本机 QQ）。')
    parser.add_argument('--profile', help='微信密钥与配置目录，默认 ~/.wechat-cli')
    parser.add_argument('--demo', action='store_true', help='使用内置合成数据，不读取任何真实记录')
    sub = parser.add_subparsers(dest='command', required=True)

    # 允许 --demo / --profile / --qq* 写在子命令后面，且不覆盖全局值
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--profile', default=argparse.SUPPRESS, help='微信密钥与配置目录，默认 ~/.wechat-cli')
    common.add_argument('--demo', action='store_true', default=argparse.SUPPRESS, help='使用内置合成数据，不读取任何真实记录')
    for target in (parser, common):
        target.add_argument('--qq', action='store_true', default=argparse.SUPPRESS, help='使用本机 QQ 数据库（自动定位账号）')
        target.add_argument('--qq-db', default=argparse.SUPPRESS, help='指定 nt_msg.db 路径')
        target.add_argument('--qq-key-file', default=argparse.SUPPRESS, help='指定 QQ 数据库密钥文件')
        target.add_argument('--qq-uin', default=argparse.SUPPRESS, help='存在多个 QQ 账号时指定 QQ 号')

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
    server.add_argument('--no-open', action='store_true', help='即使带了 --open 也不打开浏览器（冒烟测试用）')
    server.set_defaults(func=cmd_serve)

    export = sub.add_parser('export', parents=[common], help='导出自包含的离线 HTML 报告')
    export.add_argument('--contact', required=True)
    export.add_argument('--out', default='report')
    export.add_argument('--start')
    export.add_argument('--end')
    export.add_argument('--sections', help='逗号分隔的章节键，默认全部；可用 ' + ', '.join(k for k, _ in report.SECTIONS))
    export.add_argument('--mask', action='store_true', help='脱敏导出：联系人显示为“联系人 A”')
    export.add_argument('--redact', help='逗号或换行分隔的敏感词，不进入词频表、词云与叙述')
    export.set_defaults(func=cmd_export)

    grouped = sub.add_parser('export-group', parents=[common],
                             help='导出两组的逐案统计与汇总 ZIP（默认脱敏）')
    grouped.add_argument('--a', action='append', default=[], required=True, help='A 组成员（wxid 或演示联系人，可重复）')
    grouped.add_argument('--b', action='append', default=[], required=True, help='B 组成员（wxid 或演示联系人，可重复）')
    grouped.add_argument('--a-name', default='A 组')
    grouped.add_argument('--b-name', default='B 组')
    grouped.add_argument('--start')
    grouped.add_argument('--end')
    grouped.add_argument('--names', action='store_true', help='额外生成 names.csv（case_id → 显示名）')
    grouped.add_argument('--redact', help='命中显示名时以“已脱敏”替代')
    grouped.add_argument('--out', default='分组导出')
    grouped.set_defaults(func=cmd_export_group)

    qqkey = sub.add_parser('qq-key', parents=[common], help='从运行中的 QQ 提取数据库密钥（只读进程内存）')
    qqkey.add_argument('--verify-with', help='用于校验的库，默认与 nt_msg.db 同目录的 settings.db')
    qqkey.set_defaults(func=cmd_qq_key)

    wechatkey = sub.add_parser('wechat-key', parents=[common],
                               help='定位微信数据并从运行中的微信提取数据库密钥（只读进程内存）')
    wechatkey.add_argument('--db-dir', help='微信 db_storage 目录；默认自动查找或沿用已有配置')
    wechatkey.set_defaults(func=cmd_wechat_key)

    diagnose = sub.add_parser('diagnose', parents=[common],
                              help='输出脱敏诊断包（路径、计数、进程；不含密钥与正文）')
    diagnose.add_argument('--out', help='把诊断包写到此文件；默认只打印到标准输出')
    diagnose.set_defaults(func=cmd_diagnose)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (SourceError, FileNotFoundError, ValueError) as error:
        print(f'错误：{error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
