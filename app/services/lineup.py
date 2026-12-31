"""Starting lineup rules: who counts, slot pairing, and projected totals."""
from typing import Dict, List

# The league's starting slots, in display order (Yahoo league settings).
LINEUP = ['QB', 'WR', 'WR', 'RB', 'RB', 'TE', 'W/R/T', 'K', 'DEF']
RESERVE = ('BN', 'IR')


def starters(players: List[Dict]) -> List[Dict]:
    return [p for p in players if p.get('selected_position') not in RESERVE]


def starter_points(players: List[Dict]) -> float:
    return sum(p['points'] for p in starters(players))


def _by_slot(players: List[Dict]) -> Dict[str, List[Dict]]:
    slots = {}
    for p in players:
        slots.setdefault(p.get('selected_position'), []).append(p)
    return slots


def pair_lineups(players1: List[Dict], players2: List[Dict]) -> Dict[str, List[Dict]]:
    """Rows of {slot, p1, p2} for a head-to-head table.

    Starters pair by slot, so an empty slot (None) does not shift the players
    below it. Bench and IR have no real pairing and just fill rows in order.
    """
    a, b = _by_slot(players1), _by_slot(players2)
    order = list(dict.fromkeys(LINEUP + [s for s in [*a, *b] if s not in RESERVE]))

    def rows(slot, at_least=0):
        left, right = a.get(slot, []), b.get(slot, [])
        return [{'slot': slot,
                 'p1': left[i] if i < len(left) else None,
                 'p2': right[i] if i < len(right) else None}
                for i in range(max(len(left), len(right), at_least))]

    return {'starters': [r for s in order for r in rows(s, LINEUP.count(s))],
            'bench': [r for s in RESERVE for r in rows(s)]}


def expected_points(p: Dict) -> float:
    """Points a player should finish with, from the score, projection and clock."""
    guess, left = p.get('projected'), p.get('game_remaining') or 0
    if guess is None:
        return p['points']
    if p.get('position') == 'DEF':
        # Starts at the shutout bonus and can drop, so shift between the two.
        return p['points'] * (1 - left) + guess * left
    return p['points'] + guess * left


def team_progress(players: List[Dict]) -> Dict:
    """Summary of a lineup in the live week. Needs annotate() first.

    projected is None if nobody is left to play or there are no projections.
    """
    lineup = starters(players)
    pending = [p for p in lineup if p.get('game_state') in ('pre', 'in')]
    has_projection = any(p.get('projected') is not None for p in pending)
    return {'left': sum(p.get('game_state') == 'pre' for p in lineup),
            'live': sum(p.get('game_state') == 'in' for p in lineup),
            'done': sum(p.get('game_state') == 'post' for p in lineup),
            'empty': max(0, len(LINEUP) - len(lineup)),
            'projected': sum(map(expected_points, lineup)) if has_projection else None}


def round_phase(progress: List[Dict]) -> str:
    """Badge for the round being played, from its teams' team_progress()."""
    if not progress:
        return 'In Progress'  # no game data, so do not guess
    if any(pr['live'] for pr in progress):
        return 'LIVE'
    if not any(pr['left'] for pr in progress):
        return 'Games done'  # until Yahoo marks the week final
    return 'In Progress' if any(pr['done'] for pr in progress) else 'Upcoming'
