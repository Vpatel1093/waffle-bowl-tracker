from app.services.lineup import LINEUP, pair_lineups, starter_points, team_progress


def _p(name, slot, points=0.0, state='pre', projected=None, remaining=None, position=None):
    return {'name': name, 'selected_position': slot, 'points': points,
            'game_state': state, 'projected': projected, 'position': position or slot,
            'game_remaining': {'pre': 1, 'post': 0}.get(state, remaining)}


def _full(prefix):
    return [_p(f'{prefix}{i}', slot) for i, slot in enumerate(LINEUP)]


def test_empty_slot_does_not_shift_later_players():
    left = _full('a') + [_p('ab', 'BN')]
    right = [p for p in _full('b') if p['selected_position'] != 'W/R/T'] + [_p('bb', 'BN')]
    rows = pair_lineups(left, right)
    assert [r['slot'] for r in rows['starters']] == LINEUP
    by_slot = {r['slot']: r for r in rows['starters']}
    assert by_slot['W/R/T']['p2'] is None
    for slot in ('K', 'DEF'):
        assert by_slot[slot]['p2']['selected_position'] == slot
    assert [(r['p1']['name'], r['p2']['name']) for r in rows['bench']] == [('ab', 'bb')]


def test_right_team_with_the_longer_bench_keeps_every_player():
    rows = pair_lineups([], [_p('x', 'BN'), _p('y', 'BN'), _p('z', 'IR')])
    assert [r['p2']['name'] for r in rows['bench']] == ['x', 'y', 'z']
    assert len(rows['starters']) == len(LINEUP)


def test_starter_points_skip_bench_and_ir():
    assert starter_points([_p('a', 'QB', 20.0), _p('b', 'BN', 9.0), _p('c', 'IR', 7.0)]) == 20.0


def test_progress_blends_points_and_projections():
    players = [_p('done', 'QB', 25.0, 'post', 18.0), _p('late', 'WR', 3.0, 'in', 12.0, 0.25),
               _p('early', 'WR', 6.0, 'in', 12.0, 0.75), _p('next', 'RB', 0.0, 'pre', 10.0),
               _p('unknown', 'RB', 0.0, 'pre'), _p('bench', 'BN', 0.0, 'pre', 30.0)]
    assert team_progress(players) == {'left': 2, 'live': 2, 'done': 1, 'empty': 4,
                                      'projected': 25.0 + (3.0 + 3.0) + (6.0 + 9.0) + 10.0}


def test_live_defense_starts_at_its_projection():
    # A defense begins with 12 points for a shutout, so adding would overshoot.
    kickoff = _p('d', 'DEF', 12.0, 'in', 14.0, 1)
    assert team_progress([kickoff])['projected'] == 14.0


def test_no_projection_when_done_or_unavailable():
    assert team_progress([_p('a', 'QB', 25.0, 'post', 18.0)])['projected'] is None
    assert team_progress([_p('a', 'QB')])['projected'] is None
