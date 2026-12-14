from app.services.cookie_query import CookieYahooQuery, PUBLIC_API_HOST, OAUTH_API_HOST


class FakeResponse:
    status_code = 200
    url = "x"

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        pass


def test_does_not_touch_oauth_files(tmp_path):
    # tmp_path has no private.json / token.json; OAuth auth would fail.
    q = CookieYahooQuery("A1=a; T=t", auth_dir=tmp_path, league_id="1", game_id=470)
    assert q.oauth.session.headers["Cookie"] == "A1=a; T=t"
    assert "Mozilla" in q.oauth.session.headers["User-Agent"]


def test_rewrites_host_to_public_api(tmp_path, monkeypatch):
    q = CookieYahooQuery("A1=a", auth_dir=tmp_path, league_id="1", game_id=470)
    seen = {}

    def fake_get(url, params=None):
        seen["url"] = url
        seen["params"] = params
        return FakeResponse({"fantasy_content": {"ok": 1}})

    monkeypatch.setattr(q.oauth.session, "get", fake_get)
    q.get_response(f"https://{OAUTH_API_HOST}/fantasy/v2/league/470.l.1/metadata")
    assert seen["url"] == f"https://{PUBLIC_API_HOST}/fantasy/v2/league/470.l.1/metadata"
    assert seen["params"] == {"format": "json"}


def test_rejects_empty_cookie(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        CookieYahooQuery("  ", auth_dir=tmp_path, league_id="1", game_id=470)
