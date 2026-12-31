from types import SimpleNamespace as NS

from app.services.nfl_games import annotate, parse_scoreboard
from app.services.lineup import team_progress
from app.services.yahoo_service import roster_from_players


def _event(state, detail, home, away, date='2026-12-29T01:15Z'):
    return {
        'date': date,
        'status': {'type': {'state': state, 'shortDetail': detail}},
        'competitions': [{'competitors': [
            {'homeAway': 'home', 'team': {'abbreviation': home}},
            {'homeAway': 'away', 'team': {'abbreviation': away}},
        ]}],
    }


SCOREBOARD = {'events': [
    _event('post', 'Final', 'CHI', 'GB'),
    _event('in', '4:12 - 3rd', 'MIN', 'WSH'),
    _event('pre', '12/28 - 8:15 PM EST', 'DET', 'NYG'),
]}


def test_parse_scoreboard_maps_both_teams():
    games = parse_scoreboard(SCOREBOARD)
    assert games['GB'] == {'state': 'post', 'detail': 'Final', 'opponent': '@ CHI', 'remaining': 0}
    assert games['CHI']['opponent'] == 'vs GB'
    assert games['WSH']['state'] == 'in'
    assert parse_scoreboard({}) == {}


def _p(team, slot):
    return {'team': team, 'selected_position': slot, 'points': 0.0}


def test_annotate_uses_yahoo_abbreviations_and_marks_byes():
    games = parse_scoreboard(SCOREBOARD)
    players = [_p('GB', 'QB'), _p('Was', 'RB'), _p('NYG', 'WR'), _p('Sea', 'TE')]
    annotate(players, games)
    assert [p['game_state'] for p in players] == ['post', 'in', 'pre', 'none']
    assert players[1]['game_detail'] == '4:12 - 3rd'
    assert players[1]['opponent'] == '@ MIN'
    assert players[3]['opponent'] == ''


def test_team_progress_skips_bench_and_ir():
    games = parse_scoreboard(SCOREBOARD)
    players = [_p('GB', 'QB'), _p('WSH', 'RB'), _p('NYG', 'WR'), _p('NYG', 'BN'), _p('NYG', 'IR')]
    annotate(players, games)
    progress = team_progress(players)
    assert (progress['left'], progress['live']) == (1, 1)


def test_roster_keeps_injury_status():
    players = [NS(player_id='1', name=NS(full='A'), display_position='RB', editorial_team_abbr='GB',
                  selected_position=NS(position='RB'), player_points=NS(total=3.0),
                  status='Q', injury_note='Quadriceps'),
               NS(player_id='2', name=NS(full='B'), display_position='WR', editorial_team_abbr='GB',
                  selected_position=NS(position='WR'), player_points=NS(total=1.0))]
    roster = roster_from_players('3', 17, players)
    by_name = {p['name']: p for p in roster['players']}
    assert by_name['A']['status'] == 'Q'
    assert by_name['A']['injury_note'] == 'Quadriceps'
    assert by_name['B']['status'] == ''


def test_kickoff_is_short_eastern_time():
    games = parse_scoreboard(SCOREBOARD)
    assert games['DET']['detail'] == 'Mon 8:15p'
    assert games['GB']['detail'] == 'Final'


def test_share_of_game_remaining():
    def remaining(state, period, clock):
        event = _event(state, '', 'SF', 'PHI')
        event['status'].update(period=period, clock=clock)
        return parse_scoreboard({'events': [event]})['SF']['remaining']

    assert remaining('pre', 0, 0) == 1
    assert remaining('in', 1, 900) == 1
    assert remaining('in', 2, 0) == 0.5  # halftime
    assert remaining('in', 4, 450) == 0.125
    assert remaining('in', 5, 600) == 0  # overtime
    assert remaining('post', 4, 0) == 0
