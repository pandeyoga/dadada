"""Pembatas laju jendela geser, in-memory (deploy memakai satu worker uvicorn).

Hasil `int`: 0 bila boleh, atau `retry_after` (detik, minimal 1). Batas <= 0 = selalu boleh.
Memori dibatasi: prune paling sering tiap 10 detik (atau bila ukuran > 2x ukuran pasca-prune
terakhir), dan batas keras MAX_KEYS dengan membuang kunci tertua (urutan penyisipan).
"""
import itertools
import math
import threading
import time
from collections import deque

MAX_KEYS = 100_000
PRUNE_MIN_INTERVAL_S = 10
_PRUNE_FLOOR = 10_000
_lock = threading.Lock()
_store: dict = {}  # (bucket, key) -> (deque[timestamp], window_s)
_last_prune = 0.0
_size_after_prune = 0


def _prune_locked(now: float) -> None:
    global _last_prune, _size_after_prune
    n = len(_store)
    if n < min(_PRUNE_FLOOR, MAX_KEYS):
        return
    if now - _last_prune >= PRUNE_MIN_INTERVAL_S or n > 2 * _size_after_prune:
        for k in [k for k, (dq, w) in _store.items() if not dq or dq[-1] <= now - w]:
            _store.pop(k, None)
        _last_prune = now
    n = len(_store)
    if n >= MAX_KEYS:  # batas keras (sisakan satu tempat untuk kunci yang akan disisipkan)
        for k in list(itertools.islice(_store, n - MAX_KEYS + 1)):
            _store.pop(k, None)
    _size_after_prune = len(_store)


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
        ent = _store.get((bucket, key))
        dq = ent[0] if ent else deque()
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
    global _last_prune, _size_after_prune
    with _lock:
        _store.clear()
        _last_prune, _size_after_prune = 0.0, 0
