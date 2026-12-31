"""What viewers see through the week, including when Yahoo is slow or down."""
import threading
from datetime import date

import pytest

import app.blueprints.api.routes as routes
from app import cache, create_app
from app.services.lineup import LINEUP, round_phase
from app.services.yahoo_service import roster_from_players
from tests.test_bracket import _teams


class FakeYahoo:
    def __init__(self):
        self.points = {15: {'3': 10, '6': 12, '4': 13, '5': 11},
                       16: {'3': 8, '2': 12, '5': 13, '1': 7}, 17: {'3': 9, '1': 5}}
        self.status = 'midevent'
        self.missing = set()  # team ids Yahoo fails to return in week 17
        self.info = {'current_week': 17}
        self.roster_calls = 0

    def get_league_info(self):
        return self.info

    def get_league_standings(self):
        return [{'team_id': str(i), 'name': f'T{i}', 'wins': i, 'losses': 14 - i, 'ties': 0,
                 'points_for': 1000 + i, 'points_against': 1000, 'rank': i, 'manager': 'm'}
                for i in range(1, 9)]

    def get_scoreboard(self, week):
        return {'week': week, 'team_scores': {},
                'matchups': [{'status': self.status if week == 17 else 'postevent'}]}

    def get_team_rosters(self, ids, week):
        self.roster_calls += 1
        out = {}
        for tid in ids:
            if week == 17 and tid in self.missing:
                continue
            roster = roster_from_players(tid, week, [])
            each = self.points[week].get(tid, 0)
            roster['players'] = [
                {'name': f'P{i}', 'team': 'SF', 'position': s, 'selected_position': s,
                 'points': float(each), 'status': '', 'injury_note': ''}
                for i, s in enumerate(LINEUP)]
            out[tid] = roster
        return out

    def get_team_roster(self, tid, week):
        raise AssertionError('popups should reuse the bracket rosters')


@pytest.fixture
def live(monkeypatch):
    yahoo = FakeYahoo()
    monkeypatch.setattr('app._yahoo_service', yahoo)
    monkeypatch.setattr(routes, 'week_projections', lambda week: {})
    game = {'state': 'in', 'detail': '4:12 - 3rd', 'opponent': 'vs PHI', 'remaining': .3}
    monkeypatch.setattr(routes, 'week_games', lambda week: {'SF': game})
    flask_app = create_app()
    with flask_app.app_context():
        cache.clear()
    client = flask_app.test_client()

    def get(path='/api/bracket/refresh'):
        return client.get(path).get_data(as_text=True)

    def expire():
        with flask_app.app_context():
            cache.delete(routes.FRESH_KEY)

    yield yahoo, get, expire, game
    with flask_app.app_context():
        cache.clear()


def test_popups_reuse_bracket_rosters_and_show_the_seed(live):
    yahoo, get, _, _ = live
    get()
    calls = yahoo.roster_calls
    assert '81.0' in get('/api/matchup/final/0/details')
    assert 'Waffle Seed: #3' in get('/api/team/3/details')
    assert yahoo.roster_calls == calls


def test_missing_roster_keeps_last_good_scores_and_names_no_loser(live):
    yahoo, get, expire, _ = live
    assert '81.0' in get()
    yahoo.missing, yahoo.status = {'3'}, 'postevent'
    expire()
    html = get()
    assert '81.0' in html
    assert 'DROWNED IN SYRUP' not in html
    assert 'Yahoo is not answering' in html


def test_lost_login_keeps_last_good_bracket(live):
    yahoo, get, expire, _ = live
    get()
    yahoo.info = None
    expire()
    html = get()
    assert 'SYRUP SHOWDOWN' in html and '81.0' in html
    assert 'starts Week' not in html


def test_no_data_message_is_for_viewers(live):
    yahoo, get, _, _ = live
    yahoo.info = None
    html = get()
    assert '.env' not in html and 'Waiting on Yahoo' in html


def test_only_one_refresh_runs_while_yahoo_is_slow(live):
    yahoo, get, expire, _ = live
    get()
    expire()
    started, release, real = threading.Event(), threading.Event(), yahoo.get_scoreboard

    def slow(week):
        started.set()
        release.wait(5)
        return real(week)

    yahoo.get_scoreboard = slow
    calls = yahoo.roster_calls
    first = threading.Thread(target=get)
    first.start()
    assert started.wait(5)
    html = get()  # a second viewer gets the last scores right away
    assert '81.0' in html and yahoo.roster_calls == calls
    release.set()
    first.join(5)
    assert not first.is_alive()


def test_badge_follows_the_games(live):
    yahoo, get, expire, game = live
    assert '>LIVE<' in get().replace('\n', '').replace(' ', '')
    game['state'] = 'pre'
    expire()
    html = get()
    assert 'LIVE' not in html and 'Upcoming' in html


def test_round_phase():
    def pr(left, live):
        return {'left': left, 'live': live, 'empty': 9 - left - live}
    assert round_phase([dict(pr(9, 0), done=0), dict(pr(8, 0), done=0)]) == 'Upcoming'
    assert round_phase([dict(pr(7, 2), done=0), dict(pr(8, 0), done=0)]) == 'LIVE'
    assert round_phase([dict(pr(7, 0), done=2), dict(pr(8, 0), done=0)]) == 'In Progress'
    assert round_phase([dict(pr(0, 0), done=9), dict(pr(0, 0), done=8)]) == 'Games done'
    assert round_phase([]) == 'In Progress'  # no game data


def test_title_keeps_the_season_year_in_january(live, monkeypatch):
    import app.blueprints.main.routes as main_routes

    class January(date):
        @classmethod
        def today(cls):
            return cls(2027, 1, 1)

    monkeypatch.setattr(main_routes, 'date', January, raising=False)
    html = live[1]('/')
    assert 'Waffle Bowl 2026' in ' '.join(html.split())
