"""yfpy query that reads Yahoo's public read-only API with login cookies.

Yahoo now requires app approval for the OAuth Fantasy API. Until approval,
pub-api-ro.fantasysports.yahoo.com serves the same v2 JSON to a signed-in
browser session. This class sends the Yahoo login cookies (A1, A3, T, Y)
instead of an OAuth token, so the rest of yfpy (URL building, parsing)
works unchanged.
"""
import logging
from types import SimpleNamespace

import requests
from yfpy.query import YahooFantasySportsQuery

OAUTH_API_HOST = "fantasysports.yahooapis.com"
PUBLIC_API_HOST = "pub-api-ro.fantasysports.yahoo.com"
# Same browser family the cookies came from
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")

logger = logging.getLogger(__name__)


class CookieYahooQuery(YahooFantasySportsQuery):
    def __init__(self, cookie_header: str, **kwargs):
        if not cookie_header or not cookie_header.strip():
            raise ValueError("YAHOO_COOKIES is empty")
        self._cookie_header = cookie_header.strip()
        kwargs.setdefault("browser_callback", False)
        super().__init__(**kwargs)

    def _authenticate(self) -> None:
        # yfpy calls this at start-up and again after a 401. Build a plain
        # session; get_response() only uses self.oauth.session.
        session = requests.Session()
        session.headers["Cookie"] = self._cookie_header
        session.headers["User-Agent"] = USER_AGENT
        self.oauth = SimpleNamespace(session=session)

    def get_response(self, url: str):
        # One line per Yahoo call, so `fly logs` shows the real volume
        logger.info("yahoo call: %s", url.split("/fantasy/v2/", 1)[-1])
        return super().get_response(url.replace(OAUTH_API_HOST, PUBLIC_API_HOST, 1))
