"""Yahoo Fantasy API service with caching."""
import os
import logging
from datetime import datetime
from typing import List, Dict, Optional
from yfpy.query import YahooFantasySportsQuery
from flask import current_app
from app import cache

logger = logging.getLogger(__name__)

# Map season year to Yahoo game_id to avoid unnecessary API calls.
# Reference: https://yfpy.uberfastman.com/ (or GET /fantasy/v2/game/nfl)
SEASON_TO_GAME_ID = {
    2026: 470,
    2025: 461,
    2024: 449,
    2023: 423,
    2022: 414,
    2021: 406,
    2020: 399,
}


def ttl_for_week(week: int, current_week: int, live_ttl: int) -> int:
    """Cache TTL in seconds for data about a given week.

    Weeks before last week are final (7 days). Last week can still get stat
    corrections (24 hours). The current week is live (live_ttl).
    """
    if week < current_week - 1:
        return 604800
    if week < current_week:
        return 86400
    return live_ttl


def manager_name(team) -> str:
    """Manager nickname. yfpy fills team.managers (a list), not team.manager."""
    for m in [getattr(team, 'manager', None), *(getattr(team, 'managers', None) or [])]:
        nick = getattr(m, 'nickname', None)
        if nick:
            return nick.decode('utf-8') if isinstance(nick, bytes) else str(nick)
    return 'Unknown'


def manager_guid(team) -> str:
    """Yahoo account id of the first manager; stays the same across seasons."""
    for m in getattr(team, 'managers', None) or []:
        guid = getattr(m, 'guid', None)
        if guid:
            return guid.decode('utf-8') if isinstance(guid, bytes) else str(guid)
    return ''


def nfl_season_for(today) -> int:
    """NFL season year for a date. Jan-Feb games belong to the prior season."""
    return today.year - 1 if today.month < 3 else today.year


def roster_from_players(team_id, week, roster_data) -> Dict:
    """Roster dict (starters in lineup order, then bench) from yfpy players."""
    def to_str(val):
        if isinstance(val, bytes):
            return val.decode('utf-8')
        return str(val) if val is not None else ''

    team_name = f'Team {team_id}'
    manager_name = 'Unknown'

    # YFPY returns a list of players directly
    players = []
    if isinstance(roster_data, list):
        for player in roster_data:
            player_points = 0.0
            if hasattr(player, 'player_points') and hasattr(player.player_points, 'total'):
                player_points = float(player.player_points.total)

            player_name = 'Unknown'
            if hasattr(player, 'name'):
                if hasattr(player.name, 'full'):
                    player_name = to_str(player.name.full)
                else:
                    player_name = to_str(player.name)

            selected_position = 'BN'
            if hasattr(player, 'selected_position'):
                if hasattr(player.selected_position, 'position'):
                    selected_position = to_str(player.selected_position.position)
                else:
                    selected_position = to_str(player.selected_position)

            players.append({
                'player_id': to_str(player.player_id) if hasattr(player, 'player_id') else '',
                'name': player_name,
                'position': to_str(player.display_position) if hasattr(player, 'display_position') else 'N/A',
                'team': to_str(player.editorial_team_abbr) if hasattr(player, 'editorial_team_abbr') else 'N/A',
                'selected_position': selected_position,
                'points': player_points,
                # Injury designation (Q, D, O, IR...) and note; '' when healthy
                'status': to_str(getattr(player, 'status', None)),
                'injury_note': to_str(getattr(player, 'injury_note', None)),
            })

    # Sort players: starters in lineup order, then bench
    # Lineup order: QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, BN
    position_order = {
        'QB': 0,
        'WR': 1,
        'RB': 3,
        'TE': 5,
        'W/R/T': 6,
        'FLEX': 6,  # Some leagues use FLEX instead of W/R/T
        'K': 7,
        'DEF': 8,
        'BN': 9,
        'IR': 10  # Injured reserve at the end
    }

    def sort_key(p):
        pos = p['selected_position']
        # Get position order, default to 99 for unknown positions
        order = position_order.get(pos, 99)
        # Secondary sort by name for same positions (e.g., multiple WRs)
        return (order, p['name'])

    players.sort(key=sort_key)

    return {
        'team_id': to_str(team_id),
        'name': team_name,
        'manager': manager_name,
        'players': players,
        'week': week
    }


class YahooService:
    """Wrapper around YFPY with caching and error handling."""

    def __init__(self, league_id: str = None):
        """Initialize Yahoo service with server-side OAuth tokens.

        Args:
            league_id: Yahoo Fantasy league ID (from env if not provided)
        """
        self.league_id = league_id or os.getenv('LEAGUE_ID')
        self.cache_live_scores = int(os.getenv('CACHE_LIVE_SCORES', 60))

        # SEASON env var overrides the date-based guess
        self.season = int(os.getenv('SEASON') or nfl_season_for(datetime.now()))

        # Get game_id for current season, default to None if not found
        # (yfpy will query to find it every api call so keep SEASON_TO_GAME_ID up to date)
        game_id = SEASON_TO_GAME_ID.get(self.season, None)
        if game_id:
            logger.info(f"Using game_id {game_id} for {self.season} NFL season")
        else:
            logger.warning(f"No game_id mapping for {self.season}. Please update SEASON_TO_GAME_ID mapping, yfpy will auto-detect for now at the cost of performance")

        # Initialize YFPY query
        # YFPY will use tokens from ~/.yf_token_store/oauth2.json
        from pathlib import Path
        auth_dir = Path.home() / '.yf_token_store'

        try:
            query_kwargs = dict(
                auth_dir=str(auth_dir),
                league_id=self.league_id,
                game_code='nfl',
                game_id=game_id,
                offline=False,
                browser_callback=False  # Don't try to open browser in production
            )
            cookies = os.getenv('YAHOO_COOKIES')
            if cookies:
                # Interim transport until Yahoo approves the app for OAuth
                from app.services.cookie_query import CookieYahooQuery
                logger.info("Using Yahoo cookie transport (pub-api-ro)")
                self.yf_query = CookieYahooQuery(cookies, **query_kwargs)
            else:
                # YFPY reads consumer credentials from private.json and tokens from token.json
                self.yf_query = YahooFantasySportsQuery(**query_kwargs)
            if game_id:
                # Otherwise yfpy fetches game metadata before every league call
                self.yf_query.league_key = f"{game_id}.l.{self.league_id}"
        except Exception as e:
            print(f"⚠️  Warning: Could not initialize Yahoo API: {e}")
            print("Make sure you've run: python -m app.utils.oauth_setup")
            self.yf_query = None

    @cache.memoize(timeout=600)  # current_week changes once a week
    def get_league_info(self) -> Optional[Dict]:
        """Get league metadata.

        Returns:
            Dict with league information or None if error
        """
        if not self.yf_query:
            return None

        try:
            # Helper function for byte strings
            def to_str(val):
                if isinstance(val, bytes):
                    return val.decode('utf-8')
                return str(val) if val is not None else ''

            league = self.yf_query.get_league_metadata()
            return {
                'league_id': to_str(self.league_id),
                'name': to_str(league.name),
                'num_teams': int(league.num_teams) if hasattr(league, 'num_teams') else 0,
                'current_week': int(league.current_week) if hasattr(league, 'current_week') else 1,
                'start_week': int(league.start_week) if hasattr(league, 'start_week') else 1,
                'end_week': int(league.end_week) if hasattr(league, 'end_week') else 17
            }
        except Exception as e:
            print(f"Error fetching league info: {e}")
            return None

    @cache.memoize(timeout=900)  # W-L changes only when games end; frozen in playoffs
    def get_league_standings(self) -> Optional[List[Dict]]:
        """Get current league standings.

        Returns:
            List of team standings sorted by rank
        """
        if not self.yf_query:
            return None

        try:
            standings = self.yf_query.get_league_standings()

            # YFPY returns teams in the 'teams' attribute
            if hasattr(standings, 'teams'):
                teams_data = standings.teams
            elif isinstance(standings, list):
                teams_data = standings
            else:
                print(f"Unexpected standings format: {type(standings)}")
                return None

            teams = []
            for team in teams_data:
                try:
                    # Handle byte strings from YFPY
                    def to_str(val):
                        if isinstance(val, bytes):
                            return val.decode('utf-8')
                        return str(val) if val is not None else ''

                    teams.append({
                        'team_id': to_str(team.team_id),
                        'team_key': to_str(team.team_key),
                        'name': to_str(team.name),
                        'manager': manager_name(team),
                        'manager_guid': manager_guid(team),
                        'wins': int(team.team_standings.outcome_totals.wins) if hasattr(team, 'team_standings') else 0,
                        'losses': int(team.team_standings.outcome_totals.losses) if hasattr(team, 'team_standings') else 0,
                        'ties': int(team.team_standings.outcome_totals.ties) if hasattr(team, 'team_standings') and hasattr(team.team_standings.outcome_totals, 'ties') else 0,
                        'points_for': float(team.points_for) if hasattr(team, 'points_for') else 0.0,
                        'points_against': float(team.points_against) if hasattr(team, 'points_against') else 0.0,
                        'rank': int(team.team_standings.rank) if hasattr(team, 'team_standings') else 0
                    })
                except Exception as team_error:
                    print(f"Error parsing team: {team_error}")
                    continue

            # Sort by rank
            teams.sort(key=lambda x: x['rank'])
            return teams

        except Exception as e:
            print(f"Error fetching standings: {e}")
            import traceback
            traceback.print_exc()
            return None

    def get_scoreboard(self, week: int = None) -> Optional[Dict]:
        """Get scoreboard for a specific week.
        Smart caching: Completed weeks cached 24h, active weeks per CACHE_LIVE_SCORES.
        """
        if not self.yf_query:
            return None

        # 1. Setup Smart Caching
        current_week = self.get_current_week()
        week = week or current_week

        # Live waffle points come from get_team_rosters (roster sums), so the
        # scoreboard is only read for matchup status: 10 min is enough.
        cache_timeout = ttl_for_week(week, current_week, max(self.cache_live_scores, 600))

        cache_key = f'scoreboard_{self.league_id}_{week}'

        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            # 2. Fetch raw data from Yahoo
            scoreboard = self.yf_query.get_league_scoreboard_by_week(week)
            matchups = []
            team_scores = {}

            # Helper for string conversion
            def to_str(val):
                return val.decode('utf-8') if isinstance(val, bytes) else str(val or '')

            # 3. Process Matchups
            for matchup in scoreboard.matchups:
                teams_data = []
                for team in matchup.teams:
                    t_data = {
                        'team_id': to_str(team.team_id),
                        'team_key': to_str(team.team_key),
                        'name': to_str(team.name),
                        'points': float(getattr(team.team_points, 'total', 0.0))
                    }
                    teams_data.append(t_data)
                    team_scores[t_data['team_id']] = t_data

                # Normalize for template consumption
                t1 = teams_data[0] if len(teams_data) > 0 else {}
                t2 = teams_data[1] if len(teams_data) > 1 else {}

                matchups.append({
                    'week': week,
                    'teams': teams_data,
                    'winner_team_key': getattr(matchup, 'winner_team_key', None),
                    'is_tied': getattr(matchup, 'is_tied', False),
                    'status': getattr(matchup, 'status', 'unknown'),
                    'team1_points': t1.get('points', 0.0),
                    'team2_points': t2.get('points', 0.0)
                })

            result = {
                'week': week,
                'matchups': matchups,
                'team_scores': team_scores
            }

            cache.set(cache_key, result, timeout=cache_timeout)
            return result

        except Exception as e:
            current_app.logger.error(f"Error fetching scoreboard for week {week}: {e}")
            return None


    def get_team_rosters(self, team_ids, week: int) -> Dict[str, Dict]:
        """Rosters for several teams in ONE Yahoo call, cached per team.

        This is the live score source for waffle teams. Yahoo reports 0 team
        points for teams with no Yahoo playoff matchup (checked on the 2025
        season, weeks 15-17), but player points stay correct, so sum them.
        Shares get_team_roster's cache, so popups cost no extra call.
        """
        if not self.yf_query:
            return {}
        current_week = self.get_current_week()
        ttl = ttl_for_week(week, current_week, self.cache_live_scores)
        result, need = {}, []
        for tid in sorted({str(t) for t in team_ids}, key=lambda t: int(t) if t.isdigit() else 0):
            cached = cache.get(f'roster_{self.league_id}_{tid}_{week}')
            if cached is not None:
                result[tid] = cached
            else:
                need.append(tid)
        if not need:
            return result
        league_key = self.yf_query.get_league_key()
        keys = ','.join(f'{league_key}.t.{tid}' for tid in need)
        try:
            teams = self.yf_query.query(
                f"https://fantasysports.yahooapis.com/fantasy/v2/league/{league_key}/"
                f"teams;team_keys={keys}/roster;week={week}/players/stats",
                ["league", "teams"])
        except Exception as e:
            logger.error(f"Error fetching rosters {need} for week {week}: {e}")
            return result
        if not isinstance(teams, list):
            teams = [teams]
        for team in teams:
            tid = team.team_id.decode('utf-8') if isinstance(team.team_id, bytes) else str(team.team_id)
            players = getattr(getattr(team, 'roster', None), 'players', None) or []
            roster = roster_from_players(tid, week, players)
            cache.set(f'roster_{self.league_id}_{tid}_{week}', roster, timeout=ttl)
            result[tid] = roster
        return result

    def get_team_roster(self, team_id: str, week: int = None) -> Optional[Dict]:
        """Team roster with player points, cached by week status.

        The live week uses the same TTL as the scoreboard, so the head-to-head
        popup totals stay in step with the bracket scores.
        """
        current_week = self.get_current_week()
        week = week or current_week
        cache_key = f'roster_{self.league_id}_{team_id}_{week}'
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        roster = self._fetch_team_roster(team_id, week)
        if roster is not None:
            cache.set(cache_key, roster,
                      timeout=ttl_for_week(week, current_week, self.cache_live_scores))
        return roster

    def _fetch_team_roster(self, team_id: str, week: int = None) -> Optional[Dict]:
        """Get team roster for a specific week.

        Args:
            team_id: Team ID
            week: Week number (uses current week if not specified)

        Returns:
            Dict with team roster information
        """
        if not self.yf_query:
            return None

        try:
            # Helper function for byte strings
            def to_str(val):
                if isinstance(val, bytes):
                    return val.decode('utf-8')
                return str(val) if val is not None else ''

            # Use get_team_roster_player_stats_by_week to get stats
            roster_data = self.yf_query.get_team_roster_player_stats_by_week(team_id, week)

            return roster_from_players(team_id, week, roster_data)

        except Exception as e:
            print(f"Error fetching roster for team {team_id}: {e}")
            import traceback
            traceback.print_exc()
            return None

    def get_team_points(self, team_id: str, week: int) -> Optional[Dict]:
        """Team's starter points for a week, from the cached roster.

        Used for teams not in the Yahoo scoreboard (no Yahoo playoff matchup).
        Shares the roster cache, so it costs no extra Yahoo call.
        """
        roster = self.get_team_roster(team_id, week)
        if not roster:
            return None
        points = sum(p['points'] for p in roster.get('players', [])
                     if p.get('selected_position') != 'BN')
        return {'team_id': str(team_id), 'name': roster.get('name', f'Team {team_id}'),
                'points': points, 'week': week}

    def get_current_week(self) -> int:
        """Get current NFL week.

        Returns:
            Current week number
        """
        league_info = self.get_league_info()
        if league_info:
            return league_info.get('current_week', 1)
        return 1

    def refresh_cache(self):
        """Clear all cached data."""
        cache.clear()
        print("✓ Cache cleared")
