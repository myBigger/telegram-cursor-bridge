from bridge.ratelimit import RateLimiter


def test_rate_limit_blocks():
    rl = RateLimiter(max_events_per_minute=3)
    uid = 42
    assert rl.allow(uid)
    assert rl.allow(uid)
    assert rl.allow(uid)
    assert not rl.allow(uid)
