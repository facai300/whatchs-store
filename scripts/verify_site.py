#!/usr/bin/env python3
"""Post-deploy smoke test: host manifest/leaves, B2 shards with CORS, covers, proxy."""
import argparse
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.sources import proxy_url  # noqa: E402

UA = 'Mozilla/5.0 (compatible; whatchs-store-verify)'


def get(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers={'User-Agent': UA, **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default=os.environ.get('SITE_BASE_URL') or 'http://whatchs.freepage.cc')
    ap.add_argument('--expect-min-items', type=int, default=0)
    ap.add_argument('--check-proxy', action='store_true')
    ap.add_argument('--proxy-album', default='')
    ap.add_argument('--proxy-base', default='')
    args = ap.parse_args()
    failures, warnings = [], []

    try:
        with get(f'{args.base_url.rstrip("/")}/catalog/manifest.json') as r:
            manifest = json.load(r)
        total = manifest.get('store', {}).get('totalItems', 0)
        print(f'VERIFY manifest items={total} sections={len(manifest.get("sections", []))}')
        if args.expect_min_items and total < args.expect_min_items:
            failures.append(f'totalItems {total} < {args.expect_min_items}')
        contact = manifest.get('store', {}).get('contact') or {}
        if not (contact.get('whatsapp') or contact.get('wechat')):
            warnings.append('store.contact is not configured yet')
    except Exception as e:  # noqa: BLE001
        failures.append(f'manifest: {e}')
        print('FAIL manifest', e)
        return 1

    base = (manifest.get('assetBase') or '').rstrip('/')
    build = manifest.get('buildId')
    if base and build:
        for kind, shard in (('products', '00'), ('search', '00')):
            url = f'{base}/catalog/v/{build}/{kind}/{shard}.json.gz'
            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': UA, 'Origin': args.base_url,
                    'Accept-Encoding': 'identity'})
                with urllib.request.urlopen(req, timeout=60) as r:
                    acao = r.headers.get('Access-Control-Allow-Origin')
                    enc = r.headers.get('Content-Encoding')
                    body = r.read(200)
                print(f'VERIFY {kind} {r.status} cors={acao} encoding={enc}')
                if not acao:
                    failures.append(f'{kind} shard missing CORS header')
                if r.status != 200 or not body:
                    failures.append(f'{kind} shard empty')
            except Exception as e:  # noqa: BLE001
                failures.append(f'{kind} shard: {e}')
        try:
            with get(f'{base}/catalog/v/{build}/products/00.json.gz',
                     headers={'Accept-Encoding': 'identity'}) as r:
                rows = json.load(r)
            cover = next((x.get('cleanImage') for x in rows if x.get('cleanImage')), '')
            if cover:
                with get(cover) as r:
                    ctype = r.headers.get('Content-Type') or ''
                print(f'VERIFY cover {r.status} {ctype}')
                if r.status != 200 or 'image' not in ctype:
                    failures.append('cover not served as image')
            else:
                warnings.append('no cleanImage in product shard 00; covers not verified')
        except Exception as e:  # noqa: BLE001
            warnings.append(f'cover check skipped: {e}')
    else:
        try:
            host = args.base_url.rstrip('/')
            with get(f'{host}/catalog/products/00.json') as r:
                rows = json.load(r)
            print(f'VERIFY local products {r.status} n={len(rows)}')
            cover = next((x.get('cleanImage') for x in rows if x.get('cleanImage')), '')
            if cover:
                with get(f'{host}{cover}') as r:
                    ctype = r.headers.get('Content-Type') or ''
                print(f'VERIFY local cover {r.status} {ctype}')
                if r.status != 200 or 'image' not in ctype:
                    failures.append('local cover not served as image')
        except Exception as e:  # noqa: BLE001
            failures.append(f'local products: {e}')

    if args.check_proxy:
        try:
            album = args.proxy_album
            if not album:
                cfg = json.load(open(os.path.join(os.path.dirname(__file__), '..', 'data', 'sources.json')))
                album = next(s['album'] for s in cfg['sources'] if s.get('enabled', True))
            with get(proxy_url(album, 'items', base=args.proxy_base or None, ts='-1')) as r:
                j = json.load(r)
            code = j.get('errcode', 0)
            items = ((j.get('result') or {}).get('items')) or []
            print(f'VERIFY proxy errcode={code} items={len(items)}')
            if code not in (0, '0', None) or not items:
                failures.append(f'proxy errcode {code} items={len(items)}')
        except Exception as e:  # noqa: BLE001
            failures.append(f'proxy: {e}')

    for w in warnings:
        print('WARN', w)
    for f in failures:
        print('FAIL', f)
    print(f'VERIFY failures={len(failures)}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
