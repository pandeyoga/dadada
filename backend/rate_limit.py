"""Pembatas laju jendela geser, in-memory (deploy memakai satu worker uvicorn).

Hasil `int`: 0 bila boleh, atau `retry_after` (detik, minimal 1). Batas <= 0 = selalu boleh.
"""
import math
import threading
import time
from collections import deque

_MAX_KEYS = 10_000
_lock = threading.Lock()
_store: dict = {}  # (bucket, key) -> (deque[timestamp], window_s)


def _prune_locked(now: float) -> None:
    if len(_store) <= _MAX_KEYS:
        return
    for k in [k for k, (dq, w) in _store.items() if not dq or dq[-1] <= now - w]:
        _store.pop(k, None)


def _check(dq: deque, limit: int, window_s: int, now: float) -> int:
    while dq and dq[0] <= now - window_s:
        dq.popleft()
    if len(dq) < limit:
        return 0
    return max(1, int(math.ceil(dq[0] + window_s - now)))


def hit(bucket: str, key: str, limit: int, window_s: int) -> int:
    """Catat satu kejadian hanya bila masih boleh."""
    if limit <= 0:
        return 0
    now = time.monotonic()
    with _lock:
        _prune_locked(now)
        dq = _store.setdefault((bucket, key), (deque(), window_s))[0]
        _store[(bucket, key)] = (dq, window_s)
        wait = _check(dq, limit, window_s, now)
        if wait == 0:
            dq.append(now)
        return wait


def exceeded(bucket: str, key: str, limit: int, window_s: int) -> int:
    """Seperti `hit` tetapi tidak mencatat."""
    if limit <= 0:
        return 0
    now = time.monotonic()
    with _lock:
        ent = _store.get((bucket, key))
        return _check(ent[0], limit, window_s, now) if ent else 0


def clear(bucket: str, key: str) -> None:
    with _lock:
        _store.pop((bucket, key), None)


def reset_all() -> None:
    with _lock:
        _store.clear()
