# whatchs-store

Static showcase storefront for three szwego (微商相册) supplier albums. The site shell is
hosted on InfinityFree (`whatchs.freepage.cc`, `/htdocs`, plain FTP), images and catalog
shards live in Backblaze B2, and GitHub Actions rewrites/deploys the whole thing weekly.

## Pipeline

```
preflight -> fetch (Worker proxy) -> vision bootstrap -> plan -> clean 32 shards
-> finalize/gates -> release -> vite build -> FTP deploy -> verify
```

- **fetch** `scripts/sync_fetch.py` (B2 raw snapshots, resumable).
- **vision** `scripts/vision_pass.py` + `scripts/lib/glm.py` (GLM-4.6V-Flash, cached in B2).
  Sources with `vision.bootstrap` are judged on the first run instead of skipping.
- **plan** `scripts/sync_plan.py` (brand precedence: tag > title >=90 > vision >=0.8 >
  title 65-89 > defaultBrand). Vision can move mixed items to another section. Low-confidence
  judgments go to `vision/review/latest.json.gz` and `.work/plan/vision-review.json`.
- **clean** rembg cutouts to 480px WebP.
- **finalize** manifest + leaf chunks (host) and versioned product/search shards (B2).
- **gates** registry, catalog validation, brand report (non-blocking warning for coverage),
  placement precision, site budget (5000 files / 200 MB).
- **deploy** `deploy/htaccess` + `dist/` over FTP to `/htdocs`.

## Secrets

| Secret | Purpose |
|---|---|
| `B2_ENDPOINT` | e.g. `https://s3.us-east-005.backblazeb2.com` |
| `B2_REGION` | `us-east-005` |
| `B2_KEY_ID` / `B2_APP_KEY` | bucket-scoped application key |
| `B2_BUCKET` | `whatch` (must be a **public** bucket) |
| `B2_PUBLIC_BASE` | public URL base, e.g. `https://whatch.s3.us-east-005.backblazeb2.com` |
| `SZWEGO_PROXY` | deployed Worker URL (`https://szwego-proxy.<sub>.workers.dev`) |
| `SZWEGO_PROXY_KEY` | shared key checked by the Worker |
| `ZHIPU_API_KEY` | vision + translation |
| `FTP_HOST` / `FTP_PORT` / `FTP_USER` / `FTP_PASSWORD` / `FTP_REMOTE_DIR` | InfinityFree FTP (`ftpupload.net:21`, `/htdocs`) |

Variables: `FTP_PROTOCOL=ftp`, `SITE_BASE_URL` (use `http://whatchs.freepage.cc` until
the cPanel Free SSL certificate is issued, then switch to https).

## Worker proxy

```
cd proxy
npm i
npx wrangler login
npx wrangler secret put SZWEGO_COOKIE   # paste the logged-in szwego Cookie header
npx wrangler secret put PROXY_KEY
npx wrangler deploy
```

When the szwego cookie expires, fetches fail and the run deploys the last release red.
Refresh the cookie with `wrangler secret put SZWEGO_COOKIE`.

## B2 setup

1. Create a bucket (no dots in the name), set **Files in Bucket are: Public**.
2. Create a bucket-scoped Application Key (Read and Write); record keyID, applicationKey, region.
3. CORS rule allowing `GET`/`HEAD` from `*` (public read-only assets; JSON shards need CORS,
   images do not).
4. Set Caps & Alerts (e.g. $1-2/month). Covers for ~15-20k items are roughly 0.4-1.2 GB.

## Brand automation

- `python3 scripts/brand_inventory.py --apply-safe` merges `data/brand_aliases.json`
  (curated watch model words) into the registry.
- Vision brand judgments with confidence >= `vision.acceptBrand` (0.8) are accepted when the
  title/tag evidence is weak (< 90). 0.5-0.8 goes to the review queue.
- `vision-audit.yml` samples cached judgments; target precision >= 90%.
- Raise the `ka_watch` floor in `scripts/brand_report.py` once bootstrap coverage is measured.

## Local note

No project checkout is kept on the developer machine. All files are written to GitHub via the
API, built on Actions, and deployed straight to the host/B2.
