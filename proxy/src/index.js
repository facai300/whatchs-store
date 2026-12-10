// whatchs-proxy: szwego private-album fetch + private Backblaze B2 asset serving.
// B2 stays private; Cloudflare <-> Backblaze egress is free via Bandwidth Alliance.
const ALBUMS = new Set([
  'A202410121606113882001823',
  'A202003150301527980028438',
  '_dsBtGvmLUZl6goQZ-BD8ax8SZBRsXUpadgF1Wkg',
  '_d7ItGj3tORqVqW_IcVFbQ5QFr04BLx5pkQ9AkPQ',
  '_dottGiM5--OowIUl5p7a0ekRJs6Ng5650xSKQ8Q',
]);
const ASSET_PREFIXES = ['covers/', 'catalog/v/', 'meta/probes/'];
const SZWEGO_BASE = 'https://www.szwego.com';
const B2_AUTH_URL = 'https://api.backblazeb2.com/b2api/v3/b2_authorize_account';

let b2authCache = null;

async function b2auth(env) {
  if (b2authCache && b2authCache.exp > Date.now()) return b2authCache;
  const basic = btoa(`${env.B2_KEY_ID}:${env.B2_APP_KEY}`);
  const r = await fetch(B2_AUTH_URL, { headers: { Authorization: `Basic ${basic}` } });
  if (!r.ok) throw new Error(`b2 auth ${r.status}`);
  const j = await r.json();
  const storage = (j.apiInfo && j.apiInfo.storageApi) || {};
  b2authCache = {
    token: j.authorizationToken,
    downloadUrl: storage.downloadUrl || j.downloadUrl,
    exp: Date.now() + 20 * 3600 * 1000,
  };
  return b2authCache;
}

async function fetchB2(env, key) {
  let a = await b2auth(env);
  const bucket = env.B2_BUCKET || 'whatch';
  const path = key.split('/').map(encodeURIComponent).join('/');
  const url = `${a.downloadUrl}/file/${bucket}/${path}`;
  let r = await fetch(url, { headers: { Authorization: a.token } });
  if (r.status === 401) {
    b2authCache = null;
    a = await b2auth(env);
    r = await fetch(url, { headers: { Authorization: a.token } });
  }
  return r;
}

async function serveAssetInner(request, env, ctx) {
  if (!env.B2_KEY_ID || !env.B2_APP_KEY) {
    return new Response('B2 credentials missing', { status: 500 });
  }
  const u = new URL(request.url);
  const key = decodeURIComponent(u.pathname.replace(/^\/assets\//, ''));
  if (!ASSET_PREFIXES.some((p) => key.startsWith(p))) {
    return new Response('not found', { status: 404 });
  }
  const cache = caches.default;
  const cacheKey = new Request(`https://assets.whatchs.internal/${key}`);
  const hit = await cache.match(cacheKey);
  if (hit) return hit;
  const r = await fetchB2(env, key);
  if (!r.ok) return new Response('not found', { status: r.status });
  const headers = new Headers();
  for (const h of ['content-type', 'content-length', 'etag', 'last-modified']) {
    const v = r.headers.get(h);
    if (v) headers.set(h, v);
  }
  headers.set('access-control-allow-origin', '*');
  headers.set('x-content-type-options', 'nosniff');
  headers.set('cache-control', key.startsWith('covers/') || key.startsWith('catalog/v/')
    ? 'public, max-age=31536000, immutable'
    : 'no-cache');
  const body = request.method === 'HEAD' ? null : r.body;
  const out = new Response(body, { status: 200, headers });
  if (request.method !== 'HEAD') ctx.waitUntil(cache.put(cacheKey, out.clone()));
  return out;
}

async function serveAsset(request, env, ctx) {
  try {
    return await serveAssetInner(request, env, ctx);
  } catch (e) {
    return new Response('asset proxy error: ' + String(e), { status: 502 });
  }
}

async function szwego(request, env) {
  if (env.PROXY_KEY && new URL(request.url).searchParams.get('key') !== env.PROXY_KEY) {
    return Response.json({ ok: false, error: 'forbidden' }, { status: 403 });
  }
  if (!env.SZWEGO_COOKIE) {
    return Response.json({ ok: false, error: 'SZWEGO_COOKIE missing' }, { status: 500 });
  }
  const u = new URL(request.url);
  const album = u.searchParams.get('album') || '';
  if (!ALBUMS.has(album)) {
    return Response.json({ ok: false, error: 'album not allowed' }, { status: 403 });
  }
  const op = u.searchParams.get('op');
  let target;
  let init;
  if (op === 'tag_items') {
    const tag = u.searchParams.get('tag') || '';
    const ts = u.searchParams.get('ts') || '';
    target = `${SZWEGO_BASE}/album/personal/all?searchValue=&searchImg=&startDate=&endDate=`
      + `&transLang=zh&requestDataType=&slipType=0&timestamp=${encodeURIComponent(ts)}`
      + `&tagUnion=false&albumId=${album}&auditPassword=`;
    init = {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ tagList: JSON.stringify([tag]) }).toString(),
    };
  } else if (op === 'tags') {
    target = `${SZWEGO_BASE}/commodity/tags?albumId=${album}&transLang=zh&hasVideo=0&hideUncategorized=true`;
  } else if (op === 'items') {
    const ts = u.searchParams.get('ts') || '-1';
    target = `${SZWEGO_BASE}/album/personal/all?albumId=${album}&noCache=0&timestamp=${ts}&kuikly_version=5630&transLang=zh`;
  } else {
    return new Response('not found', { status: 404 });
  }
  try {
    const r = await fetch(target, {
      ...(init || {}),
      headers: {
        ...((init && init.headers) || {}),
        cookie: env.SZWEGO_COOKIE,
        referer: 'https://www.szwego.com/',
        origin: 'https://www.szwego.com',
        'user-agent': 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/126 Mobile Safari/537.36',
        accept: 'application/json, text/plain, */*',
      },
      signal: AbortSignal.timeout(20000),
    });
    const text = await r.text();
    return new Response(text, {
      status: r.status,
      headers: { 'content-type': 'application/json; charset=utf-8', 'access-control-allow-origin': '*' },
    });
  } catch (e) {
    return Response.json({ ok: false, error: String(e) }, { status: 502 });
  }
}

export default {
  async fetch(request, env, ctx) {
    const u = new URL(request.url);
    if (u.pathname.startsWith('/assets/')) return serveAsset(request, env, ctx);
    if (u.pathname === '/szwego') return szwego(request, env);
    if (u.pathname === '/health') return Response.json({ ok: true });
    return new Response('not found', { status: 404 });
  },
};
