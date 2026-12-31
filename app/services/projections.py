"""Weekly player projections from Sleeper, scored with this league's rules.

Yahoo has no per-player projections, and gives team projections only to teams
with a Yahoo matchup, which waffle teams do not have. Sleeper's projected stat
lines are free and need no key, but the endpoint is undocumented: if it fails,
the pages just show no projections.

Checked in week 17 of 2026: team totals were within 3.4 points of Yahoo's own
projections on average.
"""
import logging
import re
import unicodedata
from typing import Dict, List

import requests

from app import cache

logger = logging.getLogger(__name__)

URL = 'https://api.sleeper.com/projections/nfl/{season}/{week}'
POSITIONS = ['QB', 'RB', 'WR', 'TE', 'K', 'DEF']
CACHE_SECONDS = 1800
RETRY_SECONDS = 120  # after a failure

# Yahoo league scoring (Settings page), by Sleeper stat name. Update both
# tables if the league changes its rules.
PLAYER_SCORING = {
    'pass_yd': .04, 'pass_td': 6, 'pass_int': -1, 'pass_int_td': -2, 'pass_sack': .1,
    'pass_2pt': 2, 'pass_cmp_40p': 1, 'pass_td_40p': 1,
    'rush_yd': .125, 'rush_td': 6, 'rush_2pt': 2, 'rush_40p': 1, 'rush_td_40p': 1,
    'rec': 1, 'rec_yd': .1, 'rec_td': 6, 'rec_2pt': 2, 'rec_40p': 1, 'rec_td_40p': 1,
    'kr_yd': .04, 'pr_yd': .04, 'kr_td': 6, 'pr_td': 6, 'fum_lost': -2,
    'fgm_0_19': 3, 'fgm_20_29': 3, 'fgm_30_39': 4, 'fgm_40_49': 5, 'fgm_50p': 6, 'xpm': 1,
}
DEFENSE_SCORING = {
    'sack': 1, 'int': 2, 'fum_rec': 2, 'def_td': 6, 'safe': 2, 'blk_kick': 2,
    'tkl_loss': .5, 'def_kr_yd': .04, 'pr_yd': .04,
}
POINTS_ALLOWED = [(0, 12), (6, 10), (13, 5), (20, 3), (27, 1), (34, 0)]  # up to N -> points


def score(stats: Dict, position: str) -> float:
    if position != 'DEF':
        return sum(pts * stats.get(k, 0) for k, pts in PLAYER_SCORING.items())
    total = sum(pts * stats.get(k, 0) for k, pts in DEFENSE_SCORING.items())
    if 'pts_allow' in stats:
        total += next((pts for most, pts in POINTS_ALLOWED if stats['pts_allow'] < most + .5), -3)
    return total


def player_key(name: str, team: str, position: str) -> str:
    """'marvin harrison|ARI', or 'DEF|SF' (defense names differ by site)."""
    team = (team or '').upper()
    if position == 'DEF':
        return f'DEF|{team}'
    name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    name = re.sub(r'[^a-z ]', '', name)
    return f"{re.sub(r' (jr|sr|ii|iii|iv|v)$', '', name).strip()}|{team}"


def parse_projections(rows: List[Dict]) -> Dict[str, float]:
    points = {}
    for row in rows:
        player = row.get('player') or {}
        position = player.get('position')
        name = f"{player.get('first_name', '')} {player.get('last_name', '')}"
        if row.get('stats') and row.get('team'):
            points[player_key(name, row['team'], position)] = round(score(row['stats'], position), 1)
    return points


def fetch_projections(season: int, week: int) -> Dict[str, float]:
    """Projected league points by player_key. Empty dict on any error."""
    cache_key = f'projections:{season}:{week}'
    points = cache.get(cache_key)
    if points is None:
        try:
            resp = requests.get(URL.format(season=season, week=week), timeout=5,
                                params={'season_type': 'regular', 'position[]': POSITIONS})
            resp.raise_for_status()
            points = parse_projections(resp.json())
        except Exception as e:
            logger.warning(f'Sleeper projections unavailable for week {week}: {e}')
            points = {}
        cache.set(cache_key, points, timeout=CACHE_SECONDS if points else RETRY_SECONDS)
    return points


def annotate_projections(players: List[Dict], points: Dict[str, float]) -> List[Dict]:
    """Add projected (None if unknown) to each player, in place."""
    for p in players:
        p['projected'] = points.get(player_key(p.get('name', ''), p.get('team'), p.get('position')))
    return players
