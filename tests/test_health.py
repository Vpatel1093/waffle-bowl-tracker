def test_health_ok(monkeypatch):
    from app import create_app
    r = create_app().test_client().get("/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"
