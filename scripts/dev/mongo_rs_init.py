"""Inisiasi replica set rs0 satu anggota untuk dev/CI. Idempoten: no-op bila sudah PRIMARY.

Pemakaian: python3 scripts/dev/mongo_rs_init.py --host 127.0.0.1:27018 [--timeout 60]
"""

from __future__ import annotations

import argparse
import sys
import time

from pymongo import MongoClient
from pymongo.errors import AutoReconnect, ConnectionFailure, OperationFailure, ServerSelectionTimeoutError

NOT_YET_INITIALIZED = 94
RETRYABLE = (ServerSelectionTimeoutError, AutoReconnect, ConnectionFailure)


def _step(host: str, port: int) -> bool:
    """Satu putaran; True bila sudah PRIMARY. Galat koneksi dilempar ke pemanggil."""
    client = MongoClient(host=host, port=port, directConnection=True, serverSelectionTimeoutMS=2000)
    try:
        try:
            client.admin.command("replSetGetStatus")
        except OperationFailure as exc:
            if exc.code != NOT_YET_INITIALIZED:
                raise
            cfg = {"_id": "rs0", "members": [{"_id": 0, "host": f"{host}:{port}"}]}
            client.admin.command("replSetInitiate", cfg)
        return bool(client.admin.command("hello").get("isWritablePrimary"))
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", required=True, help="HOST:PORT mongod")
    ap.add_argument("--timeout", type=float, default=60.0, help="detik")
    args = ap.parse_args(argv)
    host, _, port_s = args.host.rpartition(":")
    if not host or not port_s.isdigit():
        print("--host harus berbentuk HOST:PORT", file=sys.stderr)
        return 2
    deadline = time.monotonic() + args.timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            if _step(host, int(port_s)):
                print(f"rs0 PRIMARY di {args.host}")
                return 0
        except RETRYABLE as exc:
            last = exc
        except OperationFailure as exc:
            last = exc  # mis. node masih transisi; coba lagi sampai timeout
        time.sleep(1)
    print(f"timeout menunggu rs0 PRIMARY di {args.host}: {last}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
