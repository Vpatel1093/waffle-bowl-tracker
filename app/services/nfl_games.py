"""NFL game state per team from ESPN's public scoreboard.

This adds "playing now / done / yet to play" to rosters without any extra
Yahoo calls. If ESPN is down, players just show no game state.
"""
import json
import logging
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Dict, List
from zoneinfo import ZoneInfo

from app import cache

logger = logging.getLogger(__name__)

ESPN_SCOREBOARD = 'https://site.web.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard'
# site.api.espn.com returns 403 to Fly.io IPs; the site.web host serves the same JSON.

# Yahoo editorial_team_abbr (upper-cased) -> ESPN abbreviation, where they differ.
YAHOO_TO_ESPN = {'WAS': 'WSH'}


def espn_abbr(yahoo_abbr: str) -> str:
    abbr = (yahoo_abbr or '').upper()
    return YAHOO_TO_ESPN.get(abbr, abbr)


ET = ZoneInfo('America/New_York')


def kickoff_label(iso_utc: str) -> str:
    """'2026-12-29T01:15Z' -> 'Mon 8:15p' (Eastern). '' if unparseable."""
    try:
        t = datetime.fromisoformat(iso_utc.replace('Z', '+00:00')).astimezone(ET)
    except (AttributeError, ValueError):
        return ''
    return f"{t:%a} {t.hour % 12 or 12}:{t:%M}{'a' if t.hour < 12 else 'p'}"


def parse_scoreboard(data: Dict) -> Dict[str, Dict]:
    """ESPN scoreboard JSON -> {team abbr: {state, detail, opponent}}.

    state is ESPN's 'pre', 'in' or 'post'. detail is short enough for one
    phone line: kickoff ('Sun 1:00p'), clock ('4:12 - 3rd') or 'Final'.
    """
    games = {}
    for event in data.get('events', []):
        status = event.get('status', {}).get('type', {})
        sides = {c.get('homeAway'): c.get('team', {}).get('abbreviation', '')
                 for c in event.get('competitions', [{}])[0].get('competitors', [])}
        home, away = sides.get('home', ''), sides.get('away', '')
        state = status.get('state', '')
        detail = status.get('shortDetail', '')
        if state == 'pre':
            detail = kickoff_label(event.get('date', '')) or detail
        for team, opponent in ((home, f'vs {away}'), (away, f'@ {home}')):
            if team:
                games[team] = {'state': state,
                               'detail': detail,
                               'opponent': opponent}
    return games


@cache.memoize(timeout=120)
def fetch_week_games(season: int, week: int) -> Dict[str, Dict]:
    """Game state for one regular-season week. Empty dict on any error."""
    query = urllib.parse.urlencode({'dates': season, 'seasontype': 2, 'week': week})
    try:
        with urllib.request.urlopen(f'{ESPN_SCOREBOARD}?{query}', timeout=5) as resp:
            return parse_scoreboard(json.load(resp))
    except Exception as e:
        logger.warning(f'ESPN scoreboard unavailable for week {week}: {e}')
        return {}


def annotate(players: List[Dict], games: Dict[str, Dict]) -> List[Dict]:
    """Add game_state, game_detail and opponent to each player, in place.

    game_state is 'pre', 'in', 'post', or 'none' (bye, or no ESPN data).
    """
    for p in players:
        game = games.get(espn_abbr(p.get('team')))
        p['game_state'] = game['state'] if game else 'none'
        p['game_detail'] = game['detail'] if game else ''
        p['opponent'] = game['opponent'] if game else ''
    return players


def starter_progress(players: List[Dict]) -> Dict[str, int]:
    """Starters still to play and playing now."""
    starters = [p for p in players if p.get('selected_position') not in ('BN', 'IR')]
    return {'left': sum(p.get('game_state') == 'pre' for p in starters),
            'live': sum(p.get('game_state') == 'in' for p in starters)}
