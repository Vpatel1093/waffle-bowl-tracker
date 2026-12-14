from types import SimpleNamespace as NS

from app.services.yahoo_service import YahooService


def _player(pos, pts):
    return NS(player_id='p', name=NS(full='X'), display_position=pos, editorial_team_abbr='T',
              selected_position=NS(position=pos), player_points=NS(total=pts))


class FakeQuery:
    def __init__(self):
        self.urls = []

    def get_league_key(self):
        return '470.l.1'

    def query(self, url, keys):
        self.urls.append(url)
        return [NS(team_id=3, roster=NS(players=[_player('QB', 20.0), _player('BN', 50.0)])),
                NS(team_id=b'5', roster=NS(players=[_player('WR', 7.5)]))]


def test_rosters_for_many_teams_in_one_call_and_shared_cache():
    from app import create_app
    with create_app().app_context():
        svc = YahooService.__new__(YahooService)
        svc.yf_query = FakeQuery()
        svc.league_id = '1'
        svc.cache_live_scores = 60
        svc.get_current_week = lambda: 15
        rosters = svc.get_team_rosters(['5', '3'], 15)
        assert set(rosters) == {'3', '5'}
        assert [p['points'] for p in rosters['3']['players']] == [20.0, 50.0]
        assert svc.yf_query.urls == [
            'https://fantasysports.yahooapis.com/fantasy/v2/league/470.l.1/'
            'teams;team_keys=470.l.1.t.3,470.l.1.t.5/roster;week=15/players/stats']
        # Popups and the fallback read the same cache: no further calls.
        assert svc.get_team_roster('3', 15)['team_id'] == '3'
        assert svc.get_team_points('3', 15)['points'] == 20.0
        svc.get_team_rosters(['3', '5'], 15)
        assert len(svc.yf_query.urls) == 1
