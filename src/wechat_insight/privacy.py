"""Privacy helpers: contact masking and sensitive-word filtering.

The raw sensitive-word list never leaves the request that supplied it. Payloads
only report how many entries were removed.
"""
from __future__ import annotations

import hashlib
import unicodedata

MASK_CONTACT = '联系人 A'
MASK_WXID = 'masked'
MASK_SHARDS = ['已隐藏']
MASK_NOTE = '分库信息已隐藏。'


def _fold(value) -> str:
    return unicodedata.normalize('NFKC', str(value)).strip().casefold()


def parse_redact(value) -> tuple[str, ...]:
    """Normalise a comma / newline / semicolon separated list into unique words."""
    if value is None:
        return ()
    if isinstance(value, str):
        text = value.replace('，', ',').replace('；', '\n').replace(';', '\n')
        parts = [piece for chunk in text.splitlines() for piece in chunk.split(',')]
    else:
        parts = list(value)
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        word = _fold(part)
        if word and word not in seen:
            seen.add(word)
            out.append(word)
    return tuple(out)


def signature(redact) -> str:
    """Stable short hash for cache keys; never contains the original words."""
    words = parse_redact(redact)
    if not words:
        return ''
    digest = hashlib.sha256('\n'.join(sorted(words)).encode('utf-8')).hexdigest()
    return digest[:16]


def is_sensitive(token, redact) -> bool:
    value = _fold(token)
    for word in parse_redact(redact):
        if value == word or (len(word) >= 2 and word in value):
            return True
    return False


def _keep(rows, redact, field: str = 'word') -> tuple[list, int]:
    kept, removed = [], 0
    for row in rows or []:
        value = row.get(field)
        if value is not None and is_sensitive(value, redact):
            removed += 1
        else:
            kept.append(row)
    return kept, removed


def filter_words(words: dict | None, redact) -> int:
    """Remove sensitive tokens from top / log_odds / per-month / phrase lists in place."""
    if not isinstance(words, dict):
        return 0
    words['redacted_count'] = 0
    if not parse_redact(redact):
        return 0
    removed = 0
    words['top'], count = _keep(words.get('top'), redact)
    removed += count
    if 'log_odds' in words:
        words['log_odds'], count = _keep(words.get('log_odds'), redact)
        removed += count
    if 'phrases' in words:
        words['phrases'], count = _keep(words.get('phrases'), redact, 'phrase')
        removed += count
    if 'emoji' in words:
        words['emoji'], count = _keep(words.get('emoji'), redact, 'name')
        removed += count
    for part in (words.get('per_month') or {}).values():
        if not isinstance(part, dict):
            continue
        for key in ('top', 'me', 'peer'):
            if key in part:
                part[key], count = _keep(part.get(key), redact)
                removed += count
    words['redacted_count'] = removed
    return removed
