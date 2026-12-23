#!/usr/bin/env python3
"""Import the old weishang-store catalog, rebrand store.name, keep R2 assets.

The old site keeps the heavy product/search/title shards and covers in R2; only the
manifest, leaf chunks and boot JSON (feed/search-lite/brands/index-meta) live on
Pages. We copy those small files to the new host and re-point nothing else.
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MANIFEST = 'https://weishang-store.pages.dev/catalog/manifest.json'
DEFAULT_BASE = 'https://weishang-store.pages.dev/'
UA = 'Mozilla/5.0 (compatible; whatchs-import)'


def fetch(url, tries=4, timeout=60):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, headers={'User-Agent': UA}, timeout=timeout)
            if r.status_code == 200:
                return r.content
            last = f'HTTP {r.status_code}'
        except Exception as e:  # noqa: BLE001
            last = str(e)
        time.sleep(1 + i)
    raise RuntimeError(f'{url}: {last}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest-url', default=DEFAULT_MANIFEST)
    ap.add_argument('--base-url', default=DEFAULT_BASE)
    ap.add_argument('--out', default=os.path.join(ROOT, 'public', 'catalog'))
    ap.add_argument('--store-json', default=os.path.join(ROOT, 'data', 'store.json'))
    ap.add_argument('--workers', type=int, default=8)
    args = ap.parse_args()

    manifest = json.loads(fetch(args.manifest_url))
    chunks = []
    for sec in manifest.get('sections') or []:
        for leaf in sec.get('leaves') or []:
            for rel in leaf.get('chunks') or []:
                chunks.append(rel)
    chunks = list(dict.fromkeys(chunks))
    leaves_dir = os.path.join(args.out, 'leaves')
    os.makedirs(leaves_dir, exist_ok=True)

    def download(rel):
        url = urllib.parse.urljoin(args.base_url, rel)
        data = fetch(url)
        with open(os.path.join(leaves_dir, os.path.basename(rel)), 'wb') as f:
            f.write(data)
        return len(data)

    done = 0
    total_bytes = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(download, rel): rel for rel in chunks}
        for fut in as_completed(futs):
            total_bytes += fut.result()
            done += 1
            if done % 200 == 0:
                print(f'leaves {done}/{len(chunks)}', flush=True)

    for rel in ('catalog/feed.json', 'catalog/search-lite.json',
                'catalog/brands.json', 'catalog/index-meta.json'):
        url = urllib.parse.urljoin(args.base_url, rel)
        data = fetch(url)
        dst = os.path.join(args.out, os.path.basename(rel))
        with open(dst, 'wb') as f:
            f.write(data)
        print('wrote', os.path.basename(rel), len(data))

    store = {}
    try:
        store = json.load(open(args.store_json, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        pass
    st = manifest.setdefault('store', {})
    st['name'] = store.get('name') or 'Whatchs'
    if store.get('contact'):
        st['contact'] = store['contact']
    if store.get('sourceNote'):
        st['sourceNote'] = store['sourceNote']
    # keep the old subtitle (Footwear · Clothing · ...)

    logos = {}
    try:
        logos = json.load(open(os.path.join(ROOT, 'data', 'brand_logos.json'), encoding='utf-8'))
    except Exception:  # noqa: BLE001
        pass
    asset_base = (manifest.get('assetBase') or '').rstrip('/')
    for sec in manifest.get('sections') or []:
        for leaf in sec.get('leaves') or []:
            meta = logos.get(leaf.get('id'))
            if meta:
                leaf['logo'] = (f"{asset_base}/logos/watches/{meta['slug']}.webp"
                                if asset_base else f"/logos/watches/{meta['slug']}.webp")
            else:
                leaf.pop('logo', None)

    leaf_covers = {}
    try:
        leaf_covers = json.load(open(os.path.join(ROOT, 'data', 'leaf_covers.json'), encoding='utf-8'))
    except Exception:  # noqa: BLE001
        pass
    def leaf_item_ids(leaf):
        ids = set()
        for rel in leaf.get('chunks') or []:
            p = os.path.join(leaves_dir, os.path.basename(rel))
            try:
                with open(p, encoding='utf-8') as f:
                    data = json.load(f)
            except Exception:  # noqa: BLE001
                continue
            for it in data.get('items') or []:
                if it.get('i'):
                    ids.add(str(it.get('i')))
        return ids

    for sec in manifest.get('sections') or []:
        for leaf in sec.get('leaves') or []:
            sel = leaf_covers.get(leaf.get('id'))
            if not (sel and sel.get('cover')):
                continue
            item_id = str(sel.get('itemId') or '')
            if item_id and item_id not in leaf_item_ids(leaf):
                print(f"WARN leaf cover item gone for {leaf.get('id')}: {item_id}; keeping source cover", flush=True)
                continue
            leaf['cover'] = sel['cover']
            leaf['coverClean'] = sel['cover']
            leaf['coverItemId'] = sel.get('itemId', '')

    with open(os.path.join(args.out, 'manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, separators=(',', ':'))
    print(f"IMPORT leaves={done}/{len(chunks)} bytes={total_bytes} "
          f"totalItems={st.get('totalItems')} name={st.get('name')} "
          f"build={manifest.get('buildId')} base={manifest.get('assetBase')}")
    if done != len(chunks):
        raise SystemExit('leaf chunk count mismatch')
    return 0


if __name__ == '__main__':
    sys.exit(main())
