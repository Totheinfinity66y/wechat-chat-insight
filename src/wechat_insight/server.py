"""Local HTTP interface and static asset server (stdlib only, no external service)."""
from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import pandas as pd

from . import analysis, conclusions, report, sample, words
from .config import Profile, discover, load_profile
from .source import Conversation, Source, SourceError

STATIC = Path(__file__).with_name('static')
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8', '.png': 'image/png', '.svg': 'image/svg+xml'}


class State:
    def __init__(self, profile: Profile | None = None, demo: bool = False):
        self.demo = demo
        self.source = None if demo else Source(profile or load_profile())
        self.profile = profile
        self.lock = threading.Lock()
        self.cache: dict[tuple, dict] = {}
        self.cloud_cache: dict[tuple, bytes] = {}
        self.html_cache: dict[tuple, str] = {}

    def contacts(self, query: str = '') -> list[dict]:
        items = sample.contacts() if self.demo else self.source.contacts()
        if query:
            lowered = query.lower()
            items = [item for item in items
                     if lowered in item['label'].lower() or lowered in item['nickname'].lower()
                     or lowered in item['wxid'].lower()]
        return items[:40]

    def conversation(self, contact: str) -> Conversation:
        if self.demo:
            names = {item['label'] for item in sample.contacts()}
            if contact not in names:
                raise SourceError('演示模式只有“演示好友”可用，请改用本机数据。')
            return Conversation(wxid='demo_contact', remark='演示好友', nickname='演示好友',
                                frame=sample.frame(), shards=['demo'], wal_pages=0)
        return self.source.conversation(contact)

    def bundle(self, contact: str, start: str | None, end: str | None) -> dict:
        key = (contact, start or '', end or '')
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
        meta = {'contact': conversation.remark or conversation.nickname or contact,
                'nickname': conversation.nickname, 'remark': conversation.remark,
                'wxid': conversation.wxid, 'shards': conversation.shards,
                'wal_pages': conversation.wal_pages, 'source': '演示数据' if self.demo else '本机微信数据库',
                'timezone': 'Asia/Shanghai'}
        payload = analysis.build(frame, meta)
        keyword = words.analyse(frame)
        payload['notes'] = [
            '所有统计按北京时间自然日；同一条消息只计数一次。',
            f'已排除 {excluded} 条系统提示或无法归属发送方的记录，它们不进入图表。',
            '统计仅覆盖本机已同步的记录。若手机端有其他消息未同步，日总量和空档会被低估。',
            f'本次读取的消息分库：{"、".join(conversation.shards) or "演示数据"}；'
            f'另有 {conversation.wal_pages} 个已提交事务页合入。',
            '正文只在本进程内用于分词与相似度计算，不会写入磁盘或发送到网络。',
        ]
        payload['conclusions'] = {
            'overview': conclusions.overview(payload, keyword),
            'response': conclusions.response(payload),
            'sessions': conclusions.sessions(payload),
            'burstiness': conclusions.burstiness(payload),
            'circadian': conclusions.circadian(payload),
            'language': conclusions.language(payload),
            'words': conclusions.words_section(keyword),
        }
        payload['words'] = keyword
        payload['frame'] = frame
        with self.lock:
            self.cache[key] = payload
        return payload

    def cloud(self, contact: str, month: str, who: str, start: str | None, end: str | None) -> bytes:
        key = (contact, month, who, start or '', end or '')
        with self.lock:
            if key in self.cloud_cache:
                return self.cloud_cache[key]
        bundle = self.bundle(contact, start, end)
        data = words.cloud(bundle['frame'], month=month, who=who)
        with self.lock:
            self.cloud_cache[key] = data
        return data

    def html(self, contact: str, start: str | None, end: str | None, sections: str | None) -> str:
        keys = tuple(report.normalise(sections))
        cache_key = (contact, start or '', end or '', keys)
        with self.lock:
            if cache_key in self.html_cache:
                return self.html_cache[cache_key]
        bundle = self.bundle(contact, start, end)
        html = report.build_html(bundle, sections=list(keys))
        with self.lock:
            self.html_cache[cache_key] = html
        return html


class Registry:
    """One State per key folder, so the data source can change without restarting."""

    def __init__(self, demo: bool = False):
        self.demo = demo
        self._states: dict[str, State] = {}
        self._lock = threading.Lock()

    def state(self, profile_path: str | None) -> State:
        key = 'demo' if self.demo else (profile_path or 'auto')
        with self._lock:
            if key not in self._states:
                profile = None if self.demo else load_profile(profile_path)
                self._states[key] = State(profile=profile, demo=self.demo)
            return self._states[key]


class Handler(BaseHTTPRequestHandler):
    registry: Registry
    server_version = 'WeChatInsight/0.2'

    def log_message(self, fmt, *args):
        if not self.path.startswith('/static/') and '/api/wordcloud' not in self.path:
            super().log_message(fmt, *args)

    def _json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False, default=str).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message: str, status=HTTPStatus.BAD_REQUEST):
        self._json({'error': message}, status)

    def _static(self, name: str):
        target = (STATIC / name).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header('Content-Type', MIME.get(target.suffix, 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache' if name == 'index.html' else 'max-age=86400')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        path = parsed.path
        try:
            if path in ('/', '/index.html'):
                return self._static('index.html')
            if path == '/api/health':
                return self._json({'ok': True, 'demo': self.registry.demo})
            if path == '/api/setup':
                if self.registry.demo:
                    return self._json({'found': True, 'demo': True, 'profile': None,
                                       'message': '演示模式：使用内置合成数据', 'checked': []})
                return self._json(discover(query.get('profile') or None))
            if path == '/api/contacts':
                state = self.registry.state(query.get('profile'))
                return self._json({'contacts': state.contacts(query.get('q', '').strip())})
            if path == '/api/sections':
                return self._json({'sections': [{'key': key, 'label': label} for key, label in report.SECTIONS],
                                   'default': report.DEFAULT_SECTIONS})
            if path == '/api/analysis':
                state = self.registry.state(query.get('profile'))
                contact = query.get('contact', '')
                bundle = state.bundle(contact, query.get('start'), query.get('end'))
                payload = {key: value for key, value in bundle.items() if key != 'frame'}
                payload['clouds'] = {'全部': f'/api/wordcloud?contact={quote(contact)}&month=all&who=all'}
                return self._json(payload)
            if path == '/api/wordcloud':
                state = self.registry.state(query.get('profile'))
                data = state.cloud(query.get('contact', ''), query.get('month', 'all'),
                                   query.get('who', 'all'), query.get('start'), query.get('end'))
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', 'image/png')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'max-age=600')
                self.end_headers()
                self.wfile.write(data)
                return
            if path == '/api/report':
                state = self.registry.state(query.get('profile'))
                contact = query.get('contact', '')
                html = state.html(contact, query.get('start'), query.get('end'), query.get('sections'))
                body = html.encode('utf-8')
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Disposition', f"attachment; filename*=UTF-8''{quote('聊天记录报告.html')}")
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)
                return
            if path.startswith('/'):
                return self._static(path.lstrip('/'))
            self.send_error(HTTPStatus.NOT_FOUND)
        except SourceError as error:
            self._error(str(error))
        except FileNotFoundError as error:
            self._error(f'找不到密钥或数据目录：{error}')
        except ValueError as error:
            self._error(str(error))
        except BrokenPipeError:
            pass
        except Exception as error:  # keep the server alive, surface the reason
            self._error(f'分析失败：{type(error).__name__}: {error}', HTTPStatus.INTERNAL_SERVER_ERROR)


def serve(profile: Profile | None = None, demo: bool = False, host: str = '127.0.0.1',
          port: int = 8770) -> ThreadingHTTPServer:
    Handler.registry = Registry(demo=demo)
    if profile is not None and not demo:
        Handler.registry._states['auto'] = State(profile=profile, demo=False)
    httpd = ThreadingHTTPServer((host, port), Handler)
    return httpd
