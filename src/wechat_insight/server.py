"""Local HTTP interface and static asset server (stdlib only, no external service)."""
from __future__ import annotations

import base64
import json
import re
import sys
import threading
from collections import OrderedDict
from secrets import token_urlsafe
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

import pandas as pd

from . import (analysis, conclusions, diagnostics, discovery, group, hypothesis, log,
               privacy, qq_source, reader, report, sample, wechat_key, words)
from .config import Profile, discover, is_wechat_data_dir, load_profile
from .source import Conversation, Source, SourceError

STATIC = Path(__file__).with_name('static')
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8', '.png': 'image/png', '.svg': 'image/svg+xml',
        '.woff2': 'font/woff2'}


def _shard_notes(conversation: Conversation, masked: bool) -> tuple[str, list[str]]:
    """Build the shard coverage note and warnings, hiding names when masked."""
    missing = list(getattr(conversation, 'missing_shards', None) or [])
    failed = list(getattr(conversation, 'failed_shards', None) or [])
    loaded = list(getattr(conversation, 'loaded_shards', None) or [])
    warnings: list[str] = []
    if masked:
        if missing:
            warnings.append(f'{len(missing)} 个消息分库缺少密钥，未纳入统计。')
        if failed:
            warnings.append(f'{len(failed)} 个消息分库密钥失效或无法读取，未纳入统计。')
        note = privacy.MASK_NOTE
        if warnings:
            note += ' ' + ' '.join(warnings)
        return note, warnings
    loaded_text = '、'.join(loaded) or '、'.join(conversation.shards) or '演示数据'
    used_text = '、'.join(conversation.shards) or '无'
    note = (f'本次读取的消息分库：{loaded_text}（本联系人记录出现在：{used_text}）；'
            f'另有 {conversation.wal_pages} 个已提交事务页合入。')
    if missing:
        warnings.append(f'缺少密钥未读取 {len(missing)} 个分库：{"、".join(missing)}，统计可能不完整。')
    if failed:
        warnings.append(f'密钥失效或无法读取 {len(failed)} 个分库：{"、".join(failed)}，统计可能不完整。')
    if warnings:
        note += ' ' + ' '.join(warnings) + ' 请重新提取微信密钥后重试。'
    return note, warnings


class State:
    def __init__(self, profile: Profile | None = None, demo: bool = False, source=None,
                 source_key: str | None = None):
        self.demo = demo
        self.source = source if source is not None else (None if demo else Source(profile or load_profile()))
        self.profile = profile
        self.source_label = getattr(source, 'label', '本机微信数据库')
        self.source_key = 'demo' if demo else (source_key or 'wechat')
        self.lock = threading.Lock()
        self.cache: dict[tuple, dict] = {}
        self.cloud_cache: dict[tuple, bytes] = {}
        self.html_cache: dict[tuple, str] = {}

    def contacts(self, query: str = '', limit: int = 40) -> list[dict]:
        items = sample.contacts() if self.demo else self.source.contacts()
        if query:
            lowered = query.lower()
            items = [item for item in items
                     if lowered in item['label'].lower() or lowered in item['nickname'].lower()
                     or lowered in item['wxid'].lower()]
        return items[:limit]

    def conversation(self, contact: str) -> Conversation:
        if self.demo:
            item, frame = sample.demo_conversation(contact)
            if item is None:
                raise SourceError('演示模式只有内置联系人可用，请从列表选择。')
            return Conversation(wxid=item['wxid'], remark=item['remark'], nickname=item['nickname'],
                                frame=frame, shards=['demo'], wal_pages=0)
        return self.source.conversation(contact)

    def bundle(self, contact: str, start: str | None, end: str | None,
               mask: bool = False, redact=()) -> dict:
        redact = privacy.parse_redact(redact)
        key = (contact, start or '', end or '', bool(mask), privacy.signature(redact))
        with self.lock:
            if key in self.cache:
                return self.cache[key]
        conversation = self.conversation(contact)
        frame = analysis.prepare(conversation.frame, start, end)
        if frame.empty:
            raise SourceError('所选时间范围内没有消息，请调整日期。')
        window = conversation.frame
        if start:
            window = window[window.dt >= pd.Timestamp(start, tz='Asia/Shanghai')]
        if end:
            window = window[window.dt < pd.Timestamp(end, tz='Asia/Shanghai') + pd.Timedelta(days=1)]
        excluded = int(len(window) - len(frame))
        source_label = '演示数据' if self.demo else self.source_label
        if mask:
            meta = {'contact': privacy.MASK_CONTACT, 'nickname': privacy.MASK_CONTACT,
                    'remark': privacy.MASK_CONTACT, 'wxid': privacy.MASK_WXID,
                    'shards': list(privacy.MASK_SHARDS), 'wal_pages': 0,
                    'source': source_label, 'timezone': 'Asia/Shanghai', 'masked': True}
        else:
            meta = {'contact': conversation.remark or conversation.nickname or contact,
                    'nickname': conversation.nickname, 'remark': conversation.remark,
                    'wxid': conversation.wxid, 'shards': conversation.shards,
                    'wal_pages': conversation.wal_pages,
                    'source': source_label, 'timezone': 'Asia/Shanghai', 'masked': False}
        payload = analysis.build(frame, meta)
        keyword = words.analyse(frame)
        redacted = privacy.filter_words(keyword, redact)
        if source_label.startswith('本机 QQ'):
            payload['notes'] = [
                '所有统计按北京时间自然日；同一条消息只计数一次。',
                f'已排除 {excluded} 条系统提示或无法归属发送方的记录，它们不进入图表。',
                '统计仅覆盖本机 QQ 已同步的记录；手机端未同步的消息不计入。',
                '数据来自本机 QQ NT 加密数据库，已在本进程内解密；密钥与正文不落盘、不出网。',
            ]
            payload['warnings'] = []
        else:
            shard_note, warnings = _shard_notes(conversation, mask)
            payload['notes'] = [
                '所有统计按北京时间自然日；同一条消息只计数一次。',
                f'已排除 {excluded} 条系统提示或无法归属发送方的记录，它们不进入图表。',
                '统计仅覆盖本机已同步的记录。若手机端有其他消息未同步，日总量和空档会被低估。',
                shard_note,
                '正文只在本进程内用于分词与相似度计算，不会写入磁盘或发送到网络。',
            ]
            payload['warnings'] = warnings
        payload['conclusions'] = {
            'overview': conclusions.overview(payload, keyword),
            'response': conclusions.response(payload),
            'sessions': conclusions.sessions(payload),
            'burstiness': conclusions.burstiness(payload),
            'circadian': conclusions.circadian(payload),
            'language': conclusions.language(payload),
            'words': conclusions.words_section(keyword),
        }
        story = conclusions.story(payload, keyword)
        payload['conclusions']['story'] = story['lines']
        payload['story'] = story['items']
        payload['words'] = keyword
        payload['hypotheses'] = hypothesis.build(payload, keyword, frame)
        payload['takeaways'] = (
            [{'label': item['kicker'], 'title': f'{item["title"]}：{item["value"]}',
              'basis': item['basis']} for item in story['items']]
            or hypothesis.takeaways(payload['hypotheses'], meta['contact'])
            or reader.takeaways(reader.timing_rows(frame), meta['contact'])
        )
        payload['notation'] = hypothesis.notation()
        payload['redaction'] = {'masked': bool(mask), 'redacted_count': redacted}
        payload['frame'] = frame
        with self.lock:
            self.cache[key] = payload
        return payload

    def cloud(self, contact: str, month: str, who: str, start: str | None, end: str | None,
              mask: bool = False, redact=()) -> bytes:
        redact = privacy.parse_redact(redact)
        key = (contact, month, who, start or '', end or '', bool(mask), privacy.signature(redact))
        with self.lock:
            if key in self.cloud_cache:
                return self.cloud_cache[key]
        bundle = self.bundle(contact, start, end, mask=mask, redact=redact)
        data = words.cloud(bundle['frame'], month=month, who=who, exclude=redact)
        with self.lock:
            self.cloud_cache[key] = data
        return data

    def html(self, contact: str, start: str | None, end: str | None, sections: str | None,
             mask: bool = False, redact=()) -> str:
        redact = privacy.parse_redact(redact)
        keys = tuple(report.normalise(sections))
        cache_key = (contact, start or '', end or '', keys, bool(mask), privacy.signature(redact))
        with self.lock:
            if cache_key in self.html_cache:
                return self.html_cache[cache_key]
        bundle = self.bundle(contact, start, end, mask=mask, redact=redact)
        html = report.build_html(bundle, sections=list(keys), exclude=redact)
        with self.lock:
            self.html_cache[cache_key] = html
        return html


class Registry:
    """One analysis state per data source for this HTTP server."""

    def __init__(self, demo: bool = False, profile: Profile | str | None = None,
                 qq_profile: qq_source.QQProfile | None = None, qq_error: str | None = None,
                 preferred: str | None = None, qq_options: dict | None = None):
        self.demo = demo
        self.profile = profile
        self.qq_profile = qq_profile
        self.qq_error = qq_error
        self.preferred = preferred
        self.qq_options = dict(qq_options) if qq_options is not None else None
        self._states: dict[tuple, State] = {}
        self._lock = threading.Lock()
        self._key_lock = threading.Lock()
        self._reports: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._qq_report = None
        self._qq_report_at = 0.0

    def prepare_report(self, content: bytes, filename: str) -> str:
        token = token_urlsafe(24)
        with self._lock:
            self._reports[token] = (content, filename)
            if len(self._reports) > 8:
                self._reports.popitem(last=False)
        return f'/api/reports/{token}'

    def get_report(self, token: str) -> tuple[bytes, str] | None:
        with self._lock:
            asset = self._reports.get(token)
            if asset:
                self._reports.move_to_end(token)
            return asset

    def _qq_discovery(self, force: bool = False):
        """Cached QQ discovery report (one bounded scan per setup burst)."""
        import time
        now = time.monotonic()
        if not force and self._qq_report is not None and now - self._qq_report_at < 10:
            return self._qq_report
        try:
            self._qq_report = discovery.discover_qq()
        except Exception as error:  # discovery must never break /api/setup
            self._qq_report = discovery.DiscoveryReport(kind='qq')
            self._qq_report.errors.append(f'{type(error).__name__}: {error}')
        self._qq_report_at = now
        return self._qq_report

    def _wechat_setup(self, profile_path: str | None) -> dict:
        if isinstance(self.profile, Profile) and not profile_path:
            info = {'found': True, 'profile': str(self.profile.root.resolve()),
                    'db_dir': str(self.profile.db_dir), 'message': '已使用启动配置',
                    'checked': [], 'candidates': [], 'state': 'ok', 'hints': []}
        else:
            info = discover(profile_path or self.profile)
        if info.get('found') and info.get('profile'):
            try:
                profile = load_profile(info['profile'])
                missing = Source(profile).missing_key_shards()
            except (OSError, ValueError):
                missing = []
            if missing:
                info['missing_key_shards'] = missing
                info['message'] = (f'{info.get("message", "")}；{len(missing)} 个消息分库缺少密钥：'
                                   f'{"、".join(missing)}，请重新提取密钥')
        log.info('discovery wechat: state=%s found=%s data=%s candidates=%d',
                 info.get('state'), info.get('found'), info.get('data_dir'),
                 len(info.get('candidates') or []))
        return info

    def _reload_qq(self):
        """Try to load the QQ profile again (for example after extracting its key)."""
        if self.demo or self.qq_options is None:
            return None
        try:
            profile = qq_source.load_profile(**self.qq_options)
        except (SourceError, OSError) as error:
            self.qq_profile = None
            self.qq_error = str(error)
            return None
        self.qq_profile = profile
        self.qq_error = None
        with self._lock:
            for key in [key for key in self._states if key and key[0] == 'qq']:
                self._states.pop(key, None)
        return profile

    def _refresh_qq(self) -> None:
        if not self.demo and self.qq_profile is None and self.qq_options is not None:
            self._reload_qq()

    def _qq_setup(self) -> dict:
        qq_found = self.qq_profile is not None
        qq_report = self._qq_discovery()
        candidates = [item.to_dict() for item in qq_report.ranked(('qq',))]
        best = qq_report.best(('qq',))
        message = None
        state = 'ok' if qq_found else 'error'
        if qq_found:
            message = f'已找到 QQ 数据库：{self.qq_profile.db_path.parent}'
        else:
            error = self.qq_error or '未找到本机 QQ 数据'
            if '权限' in error:
                state = 'permission'
            elif '密钥' in error and best is not None:
                state = 'no_key'
                message = (f'已找到 QQ 数据目录：{best.path}，'
                           '请保持 QQ 运行并点击「提取QQ密钥」。')
            elif best is None:
                state = 'no_data'
                detail = qq_report.summary()
                message = '没有找到本机 QQ 数据。' + (f'已检查：{detail}。' if detail else '')
            else:
                state = 'no_key'
                message = error
        return {'key': 'qq', 'label': 'QQ', 'found': qq_found, 'profile': None,
                'db_dir': (str(self.qq_profile.db_path.parent) if qq_found
                           else (str(best.path) if best else None)),
                'data_dir': str(self.qq_profile.db_path) if qq_found else None,
                'message': message, 'state': state,
                'checked': qq_report.checked, 'candidates': candidates,
                'hints': qq_report.hints}

    def setup(self, profile_path: str | None) -> dict:
        self._refresh_qq()
        wechat = self._wechat_setup(profile_path)
        qq = self._qq_setup()
        sources = [{'key': 'wechat', 'label': '微信', **wechat}, qq]
        if self.preferred in ('wechat', 'qq'):
            default = self.preferred
        else:
            ready = [item['key'] for item in sources if item.get('found')]
            default = ready[0] if ready else 'wechat'
        log.info('discovery setup: wechat=%s qq=%s default=%s',
                 wechat.get('state'), qq.get('state'), default)
        return {**wechat, 'found': wechat['found'],
                'default': default, 'sources': sources}

    def extract_qq_key(self) -> dict:
        if self.demo:
            raise SourceError('演示模式不使用本机 QQ 数据。')
        from . import qq_key
        if not self._key_lock.acquire(blocking=False):
            raise SourceError('正在提取密钥，请稍候。')
        try:
            if self.qq_profile is not None:
                account = self.qq_profile.account
            else:
                options = self.qq_options or {}
                account = qq_source.locate(db=options.get('db'), uin=options.get('uin'))
            key = qq_key.extract_key(
                account.db_path,
                log=lambda message: print(message, file=sys.stderr, flush=True),
            )
            path = qq_key.save_key(key)
            with self._lock:
                for state_key in [item for item in self._states if item and item[0] == 'qq']:
                    self._states.pop(state_key, None)
            self.qq_profile = qq_source.QQProfile(account=account, key=key)
            self.qq_error = None
            self._qq_report = None
            return {'found': True, 'profile': None,
                    'message': f'已从 QQ 提取并保存数据库密钥（{path}），可直接分析 QQ 记录。'}
        finally:
            self._key_lock.release()

    def extract_wechat_key(self, profile_path: str | None = None,
                           db_dir: str | None = None) -> dict:
        if self.demo:
            raise SourceError('演示模式不使用本机微信数据。')
        target = profile_path
        if not target:
            if isinstance(self.profile, Profile):
                target = str(self.profile.root)
            elif self.profile:
                target = str(self.profile)
        if target and not db_dir and is_wechat_data_dir(target):
            # Manual setup input accepts a WeChat data folder as well as a key profile.
            db_dir = target
            target = None
        return wechat_key.extract_profile(db_dir=db_dir, profile_dir=target)

    def state(self, source: str | None, profile_path: str | None, demo: bool = False) -> State:
        if self.demo or demo:
            key = ('demo',)
            with self._lock:
                if key not in self._states:
                    self._states[key] = State(demo=True)
                return self._states[key]

        if source == 'qq':
            if self.qq_profile is None:
                raise SourceError(self.qq_error or '本机 QQ 数据不可用。')
            key = ('qq', str(self.qq_profile.db_path))
            with self._lock:
                state = self._states.get(key)
                if state is None:
                    state = self._states[key] = State(profile=self.qq_profile,
                                                      source=qq_source.QQSource(self.qq_profile),
                                                      source_key='qq')
                return state

        profile = self.profile if isinstance(self.profile, Profile) else None
        path = profile_path or (profile.root if profile else self.profile)
        if not path:
            info = self._wechat_setup(None)
            if not info['found']:
                raise SourceError(info['message'])
            path = info['profile']
        root = Path(path).expanduser().resolve()
        if profile is None or root != profile.root.resolve():
            profile = load_profile(root)
        key = (root, profile.db_dir)
        with self._lock:
            state = self._states.get(key)
            if state is None or state.profile != profile:
                state = self._states[key] = State(profile=profile)
            return state


class Handler(BaseHTTPRequestHandler):
    registry: Registry
    server_version = 'WeChatInsight/0.2'

    def log_request(self, code='-', size='-'):
        path = urlparse(self.path).path
        if path.startswith('/api/reports/'):
            path = '/api/reports/<report>'
        self.log_message('%s %s %s', self.command, path, code)

    def _json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False, default=str, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message: str, status=HTTPStatus.BAD_REQUEST):
        self._json({'error': message}, status)

    def _file(self, body: bytes, filename: str, content_type: str, *, inline: bool = False):
        self.send_response(HTTPStatus.OK)
        self.send_header('Content-Type', content_type)
        mode = 'inline' if inline else 'attachment'
        fallback = 'ChatJournal.' + filename.rsplit('.', 1)[1]
        self.send_header('Content-Disposition', f"{mode}; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}")
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name: str):
        target = (STATIC / name).resolve()
        if not target.is_relative_to(STATIC.resolve()) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header('Content-Type', MIME.get(target.suffix, 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        path = parsed.path
        profile = query.get('profile')
        source = query.get('source') or None
        demo = self.registry.demo or query.get('demo') == '1'
        try:
            if path in ('/', '/index.html'):
                return self._static('index.html')
            if path == '/api/health':
                return self._json({'ok': True, 'demo': self.registry.demo})
            if path == '/api/setup':
                if demo:
                    return self._json({'found': True, 'demo': True, 'demo_only': self.registry.demo,
                                       'profile': None, 'message': '演示模式：使用内置合成数据', 'checked': []})
                return self._json(self.registry.setup(profile))
            if path == '/api/diagnostics':
                profile_dir = None
                if isinstance(self.registry.profile, Profile):
                    profile_dir = self.registry.profile.root
                elif isinstance(self.registry.profile, (str, Path)):
                    profile_dir = Path(self.registry.profile)
                payload = diagnostics.collect_diagnostics(profile=profile_dir)
                if query.get('download') == '1':
                    body = json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode('utf-8')
                    return self._file(body, diagnostics.bundle_name(),
                                      'application/json; charset=utf-8')
                return self._json(payload)
            if path == '/api/contacts':
                state = self.registry.state(source, profile, demo)
                try:
                    limit = max(1, min(50, int(query.get('limit', '40'))))
                except ValueError:
                    limit = 40
                return self._json({'contacts': state.contacts(query.get('q', '').strip(), limit=limit)})
            if path == '/api/sections':
                return self._json({'sections': [{'key': key, 'label': label} for key, label in report.SECTIONS],
                                   'default': report.WEB_DEFAULT_SECTIONS})
            if path == '/api/analysis':
                state = self.registry.state(source, profile, demo)
                contact = query.get('contact', '')
                mask = query.get('mask') == '1'
                redact = query.get('redact', '')
                bundle = state.bundle(contact, query.get('start'), query.get('end'),
                                      mask=mask, redact=redact)
                payload = {key: value for key, value in bundle.items() if key != 'frame'}
                if mask:
                    # A wordcloud URL would echo the raw wxid/name back into the
                    # "masked" payload, so embed the image instead.
                    try:
                        image = state.cloud(contact, 'all', 'all', query.get('start'), query.get('end'),
                                            mask=True, redact=redact)
                    except ValueError:
                        payload['clouds'] = {}
                    else:
                        payload['clouds'] = {
                            '全部': 'data:image/png;base64,' + base64.b64encode(image).decode('ascii')}
                else:
                    cloud_query = {key: query[key] for key in ('start', 'end') if key in query}
                    if redact:
                        cloud_query['redact'] = redact
                    if demo:
                        cloud_query['demo'] = '1'
                    elif state.profile is not None and source != 'qq':
                        cloud_query['profile'] = str(state.profile.root.resolve())
                    if source:
                        cloud_query['source'] = source
                    cloud_query['contact'] = contact
                    payload['clouds'] = {'全部': '/api/wordcloud?' + urlencode(cloud_query)}
                return self._json(payload)
            if path == '/api/wordcloud':
                state = self.registry.state(source, profile, demo)
                data = state.cloud(query.get('contact', ''), query.get('month', 'all'),
                                   query.get('who', 'all'), query.get('start'), query.get('end'),
                                   mask=query.get('mask') == '1', redact=query.get('redact', ''))
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', 'image/png')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)
                return
            if path == '/api/group/export':
                state = self.registry.state(source, profile, demo)
                repeated = parse_qs(parsed.query)
                body, filename = group.build_zip(
                    state,
                    a=repeated.get('a', []), b=repeated.get('b', []),
                    a_name=query.get('a_name') or 'A 组', b_name=query.get('b_name') or 'B 组',
                    start=query.get('start'), end=query.get('end'),
                    include_names=query.get('names') == '1', redact=query.get('redact', ''))
                return self._file(body, filename, 'application/zip')
            if path.startswith('/api/reports/'):
                asset = self.registry.get_report(path.removeprefix('/api/reports/'))
                if asset is None:
                    return self._error('报告链接已失效，请回到分析页面重新生成。', HTTPStatus.NOT_FOUND)
                body, filename = asset
                return self._file(body, filename, 'text/html; charset=utf-8', inline=query.get('view') == '1')
            if path in ('/api/report', '/api/report/prepare', '/api/mobile'):
                state = self.registry.state(source, profile, demo)
                contact = query.get('contact', '')
                start, end = query.get('start'), query.get('end')
                mask = query.get('mask') == '1'
                redact = query.get('redact', '')
                bundle = state.bundle(contact, start, end, mask=mask, redact=redact)
                label = bundle['meta']['contact']
                name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', '-', label).strip(' .')[:60] or '对话'
                if path == '/api/mobile':
                    if len(bundle['frame']) > reader.MAX_MOBILE_MESSAGES:
                        raise SourceError('这段记录超过 Android 导入上限，请缩短分析日期范围。')
                    source_key = state.source_key
                    payload = {'format': reader.MOBILE_FORMAT, 'source': source_key,
                               'contact': label,
                               'messages': reader.timing_rows(bundle['frame'])}
                    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                    source_name = {'wechat': '微信', 'qq': 'QQ', 'demo': '演示'}.get(source_key, source_key)
                    return self._file(body, f'聊天记录-{source_name}-{name}.json',
                                      'application/json; charset=utf-8')
                html = state.html(contact, start, end, query.get('sections'), mask=mask, redact=redact)
                body = html.encode('utf-8')
                filename = '聊天洞察报告-已脱敏.html' if mask else f'聊天记录报告-{name}.html'
                if path == '/api/report/prepare':
                    link = self.registry.prepare_report(body, filename)
                    return self._json({'download': link, 'preview': link + '?view=1'})
                return self._file(body, filename, 'text/html; charset=utf-8')
            if path.startswith('/'):
                return self._static(path.lstrip('/'))
            self.send_error(HTTPStatus.NOT_FOUND)
        except SourceError as error:
            log.warning('api error %s: %s', path, error)
            self._error(str(error))
        except FileNotFoundError as error:
            log.warning('api missing path %s: %s', path, error)
            self._error(f'找不到密钥或数据目录：{error}')
        except ValueError as error:
            log.warning('api bad request %s: %s', path, error)
            self._error(str(error))
        except BrokenPipeError:
            pass
        except Exception as error:  # keep the server alive, surface the reason
            log.exception('api failure %s', path)
            self._error(f'分析失败：{type(error).__name__}: {error}', HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self):
        parsed = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        try:
            length = int(self.headers.get('Content-Length') or 0)
            if length > 0:
                self.rfile.read(min(length, 64 * 1024))
            if parsed.path == '/api/wechat-key':
                return self._json(self.registry.extract_wechat_key(
                    query.get('profile'), query.get('db_dir')))
            if parsed.path == '/api/qq-key':
                return self._json(self.registry.extract_qq_key())
            self.send_error(HTTPStatus.NOT_FOUND)
        except SourceError as error:
            log.warning('api error %s: %s', parsed.path, error)
            self._error(str(error))
        except FileNotFoundError as error:
            log.warning('api missing path %s: %s', parsed.path, error)
            self._error(f'找不到密钥或数据目录：{error}')
        except ValueError as error:
            log.warning('api bad request %s: %s', parsed.path, error)
            self._error(str(error))
        except BrokenPipeError:
            pass
        except Exception as error:
            log.exception('api failure %s', parsed.path)
            self._error(f'提取密钥失败：{type(error).__name__}: {error}',
                        HTTPStatus.INTERNAL_SERVER_ERROR)


def serve(profile: Profile | str | None = None, demo: bool = False, host: str = '127.0.0.1',
          port: int = 8770, *, qq: bool = False, qq_db: str | None = None,
          qq_key_file: str | None = None, qq_uin: str | None = None,
          qq_profile: qq_source.QQProfile | None = None) -> ThreadingHTTPServer:
    from . import __version__
    log.configure_logging()
    log.info('server start version=%s demo=%s host=%s port=%s',
             __version__, demo, host, port)
    qq_error = None
    if qq_profile is None and not demo:
        try:
            qq_profile = qq_source.load_profile(db=qq_db, key_file=qq_key_file, uin=qq_uin)
        except (SourceError, OSError) as error:
            qq_error = str(error)
            log.warning('QQ source unavailable: %s', qq_error)

    class LocalHandler(Handler):
        registry = Registry(demo=demo, profile=profile, qq_profile=qq_profile,
                            qq_error=qq_error, preferred='qq' if qq else None,
                            qq_options={'db': qq_db, 'key_file': qq_key_file, 'uin': qq_uin})

    return ThreadingHTTPServer((host, port), LocalHandler)
