import rate_limit


def test_prune_is_throttled(monkeypatch):
    monkeypatch.setattr(rate_limit, "_PRUNE_FLOOR", 5)
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 1000)
    for i in range(20):
        rate_limit.hit("b", f"k{i}", 3, 600)
    n_scans = {"n": 0}
    orig_prune = rate_limit._prune_locked

    def counting(now):
        before = rate_limit._last_prune
        orig_prune(now)
        if rate_limit._last_prune != before:
            n_scans["n"] += 1
    monkeypatch.setattr(rate_limit, "_prune_locked", counting)
    for i in range(50):
        rate_limit.hit("b", f"x{i}", 3, 600)
    assert n_scans["n"] <= 2  # bukan satu per hit


def test_store_never_exceeds_max_keys(monkeypatch):
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 50)
    monkeypatch.setattr(rate_limit, "_PRUNE_FLOOR", 10)
    for i in range(500):
        rate_limit.hit("b", f"k{i}", 3, 600)
        assert len(rate_limit._store) <= 50
    assert rate_limit.hit("b", "k499", 1, 600) > 0  # kunci terbaru tetap utuh
