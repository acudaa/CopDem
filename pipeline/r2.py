"""Cloudflare R2 (S3-compatible) access for web data such as COGs.

Settings come from CopDem/.env (gitignored), never from code:
  R2_ACCOUNT_ID, R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY
  R2_JURISDICTION (optional: "eu" for a bucket in the EU jurisdiction)
  R2_PUBLIC_URL (optional: public base URL the browser reads from)
The token needs only "Object Read & Write" on the one bucket.

  python pipeline/r2.py ls [prefix]          list objects
  python pipeline/r2.py put <file> <key>     upload (multipart for big files)
  python pipeline/r2.py check                round-trip test: put, get, range get, delete
"""
import mimetypes
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _settings():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    need = ["R2_ACCOUNT_ID", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"]
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        sys.exit(f"missing in .env: {', '.join(missing)}")
    s = {k: os.environ[k].strip() for k in need}
    j = os.environ.get("R2_JURISDICTION", "").strip().lower()
    s["endpoint"] = f"https://{s['R2_ACCOUNT_ID']}{'.' + j if j else ''}.r2.cloudflarestorage.com"
    return s


def client():
    import boto3
    from botocore.config import Config
    s = _settings()
    c = boto3.session.Session().client(  # own session: creating clients from threads is not safe otherwise
        "s3", endpoint_url=s["endpoint"],
        aws_access_key_id=s["R2_ACCESS_KEY_ID"], aws_secret_access_key=s["R2_SECRET_ACCESS_KEY"],
        region_name="auto", config=Config(retries={"max_attempts": 5, "mode": "standard"}))
    return c, s["R2_BUCKET"]


def public_url(key=""):
    _settings()
    base = os.environ.get("R2_PUBLIC_URL", "").strip().rstrip("/")
    return f"{base}/{key}" if base else None


def put(path, key, cache="public, max-age=86400", metadata=None):
    """Upload a file; boto3 switches to multipart above 8 MB."""
    from boto3.s3.transfer import TransferConfig
    c, bucket = client()
    ctype = "image/tiff" if str(path).lower().endswith((".tif", ".tiff")) else (
        mimetypes.guess_type(str(path))[0] or "application/octet-stream")
    c.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": ctype, "CacheControl": cache,
                                                           "Metadata": metadata or {}},
                  Config=TransferConfig(multipart_chunksize=64 * 2 ** 20, max_concurrency=4))
    return key


def ls(prefix=""):
    c, bucket = client()
    out = []
    for page in c.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        out += page.get("Contents", [])
    return out


def check():
    c, bucket = client()
    key = "_check/hello.txt"
    body = b"0123456789 copdem r2 check"
    c.put_object(Bucket=bucket, Key=key, Body=body, ContentType="text/plain")
    got = c.get_object(Bucket=bucket, Key=key)["Body"].read()
    part = c.get_object(Bucket=bucket, Key=key, Range="bytes=2-5")
    rng = part["Body"].read()
    listed = [o["Key"] for o in ls("_check/")]
    c.delete_object(Bucket=bucket, Key=key)
    print(f"bucket {bucket}: put ok, get {'ok' if got == body else 'MISMATCH'}, "
          f"range get {'ok' if rng == body[2:6] else 'MISMATCH'} ({part.get('ContentRange')}), "
          f"list {'ok' if key in listed else 'MISSING'}, delete ok")
    print("public URL:", public_url() or "not set (R2_PUBLIC_URL)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        check()
    elif cmd == "ls":
        for o in ls(sys.argv[2] if len(sys.argv) > 2 else ""):
            print(f"{o['Size'] / 1e6:10.2f} MB  {o['Key']}")
    elif cmd == "put":
        print(put(sys.argv[2], sys.argv[3]))
    else:
        sys.exit(__doc__)
