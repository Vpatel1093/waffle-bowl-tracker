"""Bracket progression: replaces last season's print-based semifinal scripts."""
from app.services.bracket_service import BracketService


def _teams():
    standings = [{'team_id': str(i), 'name': f'T{i}', 'wins': w, 'points_for': pf}
                 for i, w, pf in [(1, 4, 1600), (2, 4, 1700), (3, 5, 1650),
                                  (4, 6, 1500), (5, 6, 1800), (6, 7, 1900),
                                  (7, 9, 2000), (8, 10, 2100)]]
    return BracketService().get_waffle_bowl_teams(standings)


def _scores(week, points):
    return {'week': week, 'matchups': [{'status': 'postevent'}],
            'team_scores': {tid: {'team_id': tid, 'points': p, 'week': week}
                            for tid, p in points.items()}}


def test_seeds_worst_record_first_then_lower_points():
    assert [t['team_id'] for t in _teams()] == ['1', '2', '3', '4', '5', '6']


def test_better_qf_loser_plays_seed_1_and_sf_losers_meet_in_final():
    svc = BracketService()
    b = svc.create_bracket_structure(_teams(), current_week=17)
    # QF (week 15): 3 v 6 and 4 v 5. Seeds 3 and 5 lose.
    b = svc.update_bracket_with_results(
        b, _scores(15, {'3': 90, '6': 120, '4': 130, '5': 100}), current_week=17)
    sf = b['rounds']['semifinals']['matchups']
    # Seed 5 had the better season, so it gets seed 1 (SF2); seed 3 gets seed 2.
    assert (sf[0]['team1']['team_id'], sf[0]['team2']['team_id']) == ('3', '2')
    assert (sf[1]['team1']['team_id'], sf[1]['team2']['team_id']) == ('5', '1')
    # SF (week 16): 3 and 1 lose -> final is 3 v 1; lower score is last place.
    b = svc.update_bracket_with_results(
        b, _scores(16, {'3': 80, '2': 110, '5': 120, '1': 70}), current_week=17)
    final = b['rounds']['finals']['matchup']
    assert {final['team1']['team_id'], final['team2']['team_id']} == {'3', '1'}


def test_bracket_shows_current_round_first_with_players_left():
    from flask import render_template
    from app import create_app
    svc = BracketService()
    b = svc.create_bracket_structure(_teams(), current_week=17)
    b = svc.update_bracket_with_results(
        b, _scores(15, {'3': 90, '6': 120, '4': 130, '5': 100}), current_week=17)
    b = svc.update_bracket_with_results(
        b, _scores(16, {'3': 80, '2': 110, '5': 120, '1': 70}), current_week=17)
    status = svc.get_bracket_status(b, 17)
    with create_app().test_request_context():
        html = render_template('components/bracket.html', bracket=b, bracket_status=status,
                               progress={'3': {'left': 4, 'live': 2}})
    assert 'SYRUP SHOWDOWN' in html
    finals = html.index('SYRUP SHOWDOWN')
    assert 'order-first' in html[html.rindex('<div', 0, finals) - 400:finals]
    assert finals < html.index('Waffle Bowl Participants')  # matchups come first
    assert '4 yet to play, 2 playing' in html
    assert '\U0001F4A7' not in html  # syrup, not water


def test_past_rounds_are_newest_first_in_finals_week_only():
    import re
    from flask import render_template
    from app import create_app
    svc = BracketService()
    b = svc.create_bracket_structure(_teams(), current_week=17)
    rank = {'order-first': -9999, '-order-1': -1}

    def visual_order(week):
        html = render_template('components/bracket.html', bracket=b, progress={},
                               bracket_status=svc.get_bracket_status(b, week))
        rounds = []
        for name, marker in [('QF', '<!-- Quarterfinals -->'), ('SF', '<!-- Semifinals -->'),
                             ('F', '<!-- Finals -->')]:
            classes = re.search(r'class="([^"]*)"', html[html.index(marker):]).group(1).split()
            rounds.append((sum(rank.get(c, 0) for c in classes), name))
        return [name for _, name in sorted(rounds, key=lambda r: r[0])]

    with create_app().test_request_context():
        assert visual_order(14) == ['QF', 'SF', 'F']
        assert visual_order(15) == ['QF', 'SF', 'F']
        assert visual_order(16) == ['SF', 'QF', 'F']
        assert visual_order(17) == ['F', 'SF', 'QF']
        assert visual_order(18) == ['F', 'SF', 'QF']


def test_live_lower_score_gets_syrup_watch():
    from flask import render_template
    from app import create_app
    svc = BracketService()
    b = svc.create_bracket_structure(_teams(), current_week=16)
    b = svc.update_bracket_with_results(
        b, _scores(15, {'3': 90, '6': 120, '4': 130, '5': 100}), current_week=16)
    b = svc.update_bracket_with_results(
        b, _scores(16, {'3': 80, '2': 110, '5': 120, '1': 70}), current_week=16)
    with create_app().test_request_context():
        html = render_template('components/bracket.html', bracket=b,
                               bracket_status=svc.get_bracket_status(b, 16), progress={})
    # Lower score in each live semifinal: T3 (80 < 110) and T1 (70 < 120).
    assert html.count('Syrup Watch') == 2


def _played_through_final(final_status):
    svc = BracketService()
    b = svc.create_bracket_structure(_teams(), current_week=17)
    for week, pts in [(15, {'3': 90, '6': 120, '4': 130, '5': 100}),
                      (16, {'3': 80, '2': 110, '5': 120, '1': 70}),
                      (17, {'3': 95, '1': 88})]:
        scores = _scores(week, pts)
        if week == 17:
            scores['matchups'][0]['status'] = final_status
        b = svc.update_bracket_with_results(b, scores, current_week=17)
    return b, svc.get_bracket_status(b, 17)


def _render(b, status):
    from flask import render_template
    from app import create_app
    with create_app().test_request_context():
        return render_template('components/bracket.html', bracket=b, bracket_status=status,
                               phase='LIVE',
                               progress={'3': {'left': 0, 'live': 0, 'empty': 0, 'projected': None}})


def test_final_is_complete_while_yahoo_still_says_week_17():
    # Yahoo's current_week stays on 17 after the season ends.
    b, status = _played_through_final('postevent')
    assert status['status'] == 'complete'
    assert 'T1' in status['message']
    html = _render(b, status)
    assert 'LIVE' not in html and 'DROWNED IN SYRUP' in html


def test_final_is_live_until_the_games_end():
    b, status = _played_through_final('midevent')
    assert status['status'] == 'active'
    html = _render(b, status)
    assert 'LIVE' in html and 'DROWNED IN SYRUP' not in html
