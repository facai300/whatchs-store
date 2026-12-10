"""S3-compatible object storage helper (Backblaze B2, Cloudflare R2 fallback)."""
import gzip
import io
import json
import os

_client = None


def _env(*names, default=None):
    for n in names:
        v = os.environ.get(n)
        if v:
            return v
    return default


def client():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        _client = boto3.client(
            's3',
            endpoint_url=_env('B2_ENDPOINT', 'R2_ENDPOINT'),
            aws_access_key_id=_env('B2_KEY_ID', 'R2_ACCESS_KEY_ID'),
            aws_secret_access_key=_env('B2_APP_KEY', 'R2_SECRET_ACCESS_KEY'),
            # Backblaze B2 needs the bucket region (e.g. us-west-004); R2 used "auto".
            region_name=_env('B2_REGION', 'R2_REGION', default='us-west-004'),
            config=Config(retries={'max_attempts': 3, 'mode': 'standard'},
                          signature_version='s3v4'),
        )
    return _client


def bucket():
    return _env('B2_BUCKET', 'R2_BUCKET')


def exists(key):
    from botocore.exceptions import ClientError
    try:
        client().head_object(Bucket=bucket(), Key=key)
        return True
    except ClientError as e:
        if e.response.get('Error', {}).get('Code') in ('404', 'NoSuchKey', 'NotFound',
                                                       '403', 'Forbidden', 'AccessDenied'):
            return False
        raise


def delete(key):
    client().delete_object(Bucket=bucket(), Key=key)


def get_bytes(key):
    return client().get_object(Bucket=bucket(), Key=key)['Body'].read()


def put_bytes(key, data, content_type='application/octet-stream', cache=None, encoding=None):
    extra = {'ContentType': content_type}
    if cache:
        extra['CacheControl'] = cache
    if encoding:
        extra['ContentEncoding'] = encoding
    client().put_object(Bucket=bucket(), Key=key, Body=data, **extra)


def put_file(path, key, content_type='application/octet-stream', cache=None):
    extra = {'ContentType': content_type}
    if cache:
        extra['CacheControl'] = cache
    client().upload_file(path, bucket(), key, ExtraArgs=extra)


def put_json_gz(key, obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    put_bytes(key, gzip.compress(raw, 6), 'application/json', encoding='gzip')


def put_json_plain(key, obj, cache='public,max-age=31536000,immutable'):
    """Store uncompressed JSON; the Worker proxies it without gzip ambiguity."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    put_bytes(key, raw, 'application/json', cache)


def get_json_gz(key):
    return json.loads(gzip.decompress(get_bytes(key)).decode('utf-8'))


def list_prefix(prefix, page_size=1000):
    """Yield (key, size) for every object under prefix."""
    token = None
    while True:
        kw = {'Bucket': bucket(), 'Prefix': prefix, 'MaxKeys': page_size}
        if token:
            kw['ContinuationToken'] = token
        r = client().list_objects_v2(**kw)
        for obj in r.get('Contents') or []:
            yield obj['Key'], obj['Size']
        if not r.get('IsTruncated'):
            break
        token = r.get('NextContinuationToken')


def prefix_bytes(prefix):
    return sum(size for _, size in list_prefix(prefix))


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def r2_enabled():
    return bool(_env('B2_ENDPOINT', 'R2_ENDPOINT') and _env('B2_KEY_ID', 'R2_ACCESS_KEY_ID'))
