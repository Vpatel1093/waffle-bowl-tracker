from app.services.yahoo_service import YahooService


def test_team_points_reuse_cached_roster_and_skip_bench():
    svc = YahooService.__new__(YahooService)
    svc.yf_query = object()  # must not be called
    calls = []

    def fake_roster(team_id, week):
        calls.append((team_id, week))
        return {'team_id': team_id, 'name': 'T', 'players': [
            {'selected_position': 'QB', 'points': 20.5},
            {'selected_position': 'WR', 'points': 10.0},
            {'selected_position': 'BN', 'points': 30.0},
            {'selected_position': 'IR', 'points': 12.0},
        ]}

    svc.get_team_roster = fake_roster
    assert svc.get_team_points('4', 16) == {'team_id': '4', 'name': 'T', 'points': 30.5, 'week': 16}
    assert calls == [('4', 16)]
