import importlib


def _load(monkeypatch, **env):
    for k in ("REDIS_URL",):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import sys, app.config  # noqa: F401
    cfg = sys.modules["app.config"]
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    return importlib.reload(cfg).Config


def test_no_redis_uses_in_process_cache(monkeypatch):
    c = _load(monkeypatch)
    assert c.CACHE_TYPE == "SimpleCache"
    assert c.RATELIMIT_STORAGE_URI == "memory://"


def test_redis_url_uses_redis(monkeypatch):
    c = _load(monkeypatch, REDIS_URL="redis://r:6379")
    assert c.CACHE_TYPE == "RedisCache"
    assert c.RATELIMIT_STORAGE_URI == "redis://r:6379"
