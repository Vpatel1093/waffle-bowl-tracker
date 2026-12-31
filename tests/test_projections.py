import pytest

from app.services import projections
from app.services.projections import annotate_projections, parse_projections, score


def _row(first, last, team, position, stats):
    return {'player': {'first_name': first, 'last_name': last, 'position': position},
            'team': team, 'stats': stats}


def test_scores_use_league_rules():
    assert score({'pass_yd': 300, 'pass_td': 2, 'pass_int': 1, 'pass_sack': 2}, 'QB') == pytest.approx(23.2)
    assert score({'rush_yd': 80, 'rec': 4, 'rec_yd': 30, 'pts_ppr': 99}, 'RB') == pytest.approx(17.0)
    assert score({'sack': 3, 'int': 1, 'pts_allow': 13.4}, 'DEF') == pytest.approx(10.0)
    assert score({'pts_allow': 40}, 'DEF') == -3


def test_matches_yahoo_names_suffixes_and_defenses():
    points = parse_projections([
        _row('Marvin', 'Harrison', 'ARI', 'WR', {'rec': 5}),
        _row('Eddy', 'Piñeiro', 'SF', 'K', {'xpm': 2}),
        _row('San Francisco', '49ers', 'SF', 'DEF', {'sack': 3}),
        _row('No', 'Stats', 'SF', 'WR', {}),
    ])
    players = [{'name': 'Marvin Harrison Jr.', 'team': 'Ari', 'position': 'WR'},
               {'name': 'Eddy Pineiro', 'team': 'SF', 'position': 'K'},
               {'name': '49ers', 'team': 'SF', 'position': 'DEF'},
               {'name': 'Nobody', 'team': 'SF', 'position': 'WR'}]
    annotate_projections(players, points)
    assert [p['projected'] for p in players] == [5.0, 2.0, 3.0, None]


def test_failure_gives_no_projections(monkeypatch):
    from app import create_app

    def down(*args, **kwargs):
        raise projections.requests.ConnectionError('down')

    monkeypatch.setattr(projections.requests, 'get', down)
    with create_app().app_context():
        projections.cache.clear()
        assert projections.fetch_projections(2026, 17) == {}
