def test_health_ok(monkeypatch):
    from app import create_app
    r = create_app().test_client().get("/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"


class _FakeYahoo:
    def __init__(self, info):
        self.info = info

    def get_league_info(self):
        return self.info


def _client_with(monkeypatch, info):
    import app as app_pkg
    monkeypatch.setattr(app_pkg, "_yahoo_service", _FakeYahoo(info))
    return app_pkg.create_app().test_client()


def test_health_yahoo_ok(monkeypatch):
    r = _client_with(monkeypatch, {"current_week": 14}).get("/health/yahoo")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok", "current_week": 14}


def test_health_yahoo_down(monkeypatch):
    r = _client_with(monkeypatch, None).get("/health/yahoo")
    assert r.status_code == 503
    assert r.get_json()["status"] == "yahoo_unreachable"
