"""CLI cek T0: `cd backend && python -m platform_data.t0_check`. Satu baris JSON di stdout; log ke stderr."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys

log = logging.getLogger("platform_data.t0_check")


async def _main() -> int:
    from platform_data import migrations, tx

    replica_set = await tx.detect()
    probe = await migrations.tx_probe() if replica_set else False
    ok = replica_set and probe
    try:
        await migrations.record_run(
            os.environ.get("DEFAULT_ORG_ID") or "org-sipro", "t0_check", "ok" if ok else "failed"
        )
    except Exception:  # noqa: BLE001
        log.exception("gagal mencatat t0_check")
    sys.stdout.write(json.dumps({"replica_set": replica_set, "tx_probe": probe}) + "\n")
    sys.stdout.flush()
    return 0 if ok else 1


def main() -> int:
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    return asyncio.run(_main())


if __name__ == "__main__":
    sys.exit(main())
