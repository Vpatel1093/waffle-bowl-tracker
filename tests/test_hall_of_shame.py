from types import SimpleNamespace

from app.services import hall_of_shame
from app.services.yahoo_service import manager_guid

LOSERS = [
    {'season': 2023, 'team': 'Old Name', 'points': 90.0, 'opponent': 'X',
     'opponent_points': 91.0, 'manager_guid': 'A'},
    {'season': 2024, 'team': 'Same Name', 'points': 80.0, 'opponent': 'Y',
     'opponent_points': 95.0, 'manager_guid': 'B'},
]


def test_newest_first_and_renamed_team_shows_current_name(monkeypatch):
    monkeypatch.setattr(hall_of_shame, 'PAST_LOSERS', LOSERS)
    result = hall_of_shame.losers_with_current_names([
        {'manager_guid': 'A', 'name': 'New Name'}, {'manager_guid': 'B', 'name': 'Same Name'}])
    assert [(r['season'], r['now']) for r in result] == [(2024, None), (2023, 'New Name')]


def test_no_standings_still_lists_losers(monkeypatch):
    monkeypatch.setattr(hall_of_shame, 'PAST_LOSERS', LOSERS)
    assert [r['now'] for r in hall_of_shame.losers_with_current_names(None)] == [None, None]


def test_every_loser_scored_less_than_the_opponent():
    for loser in hall_of_shame.PAST_LOSERS:
        assert loser['points'] < loser['opponent_points']


def test_manager_guid_reads_managers_list():
    assert manager_guid(SimpleNamespace(managers=[SimpleNamespace(guid=b'ABC')])) == 'ABC'
    assert manager_guid(SimpleNamespace(managers=[])) == ''


def test_page_and_link_preview_tags(monkeypatch):
    import app as app_module
    standings = [{'manager_guid': '2SBNBNGHVTLTCUUMOZF3PSWL5U', 'name': 'Renamed Team'}]
    monkeypatch.setattr(app_module, '_yahoo_service',
                        SimpleNamespace(get_league_standings=lambda: standings))
    client = app_module.create_app().test_client()
    html = client.get('/hall-of-shame').get_data(as_text=True)
    assert 'Olave a Kupp of Charbonnet Pls' in html
    assert 'now Renamed Team' in html
    assert '2SBNBNGHVTLTCUUMOZF3PSWL5U' not in html
    # Chat apps need an absolute https image URL that resolves
    assert '<meta property="og:image" content="https://localhost/static/img/link-preview.jpg">' in html
    assert client.get('/static/img/link-preview.jpg').status_code == 200
