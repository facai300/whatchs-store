import json
import os
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCES_PATH = os.path.join(ROOT, 'data', 'sources.json')
PROXY = (os.environ.get('SZWEGO_PROXY') or '').rstrip('/')
PROXY_KEY = os.environ.get('SZWEGO_PROXY_KEY') or ''


def proxy_url(album, op, base=None, **params):
    """Build a szwego proxy URL. `base` overrides SZWEGO_PROXY for tests."""
    base = (base or PROXY).rstrip('/')
    if not base:
        raise RuntimeError('SZWEGO_PROXY is not configured')
    q = {'album': album, 'op': op}
    for k, v in params.items():
        if v is not None and v != '':
            q[k] = v
    if PROXY_KEY:
        q['key'] = PROXY_KEY
    return f'{base}?{urllib.parse.urlencode(q)}'


def load_sources():
    return json.load(open(SOURCES_PATH))['sources']


def get_source(source_id):
    for s in load_sources():
        if s['id'] == source_id:
            return s
    raise KeyError(source_id)


def enabled_sources():
    return [s for s in load_sources() if s.get('enabled', True)]
