"""API blueprint routes for HTMX endpoints."""
import threading
import time
from flask import render_template, current_app, g
from app.blueprints.api import api
from app import limiter, cache
from app.services.yahoo_service import YahooService
from app.services.bracket_service import BracketService
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from app.services.lineup import pair_lineups, round_phase, starter_points, starters, team_progress
from app.services.nfl_games import annotate, fetch_week_games
from app.services.projections import annotate_projections, fetch_projections
from app.services.yahoo_service import nfl_season_for


def week_games(week):
    """ESPN game state by team for a week of this season (no Yahoo calls)."""
    return fetch_week_games(nfl_season_for(date.today()), week)


def week_projections(week):
    """Projected points by player for a week of this season (no Yahoo calls)."""
    return fetch_projections(nfl_season_for(date.today()), week)


FRESH_KEY = 'bracket_fresh'
LAST_GOOD_KEY = 'bracket_last_good'
FRESH_SECONDS = 30
_build_lock = threading.Lock()


def get_complete_bracket():
    """Bracket data, rebuilt from Yahoo at most every 30 seconds.

    Yahoo can take 20 seconds, so one request rebuilds while the others get
    the last good copy. If a rebuild fails, the last good copy stays up with
    'stale' set. Returns None only when there is nothing to show yet.
    """
    data = cache.get(FRESH_KEY)
    if data:
        return data
    last_good = cache.get(LAST_GOOD_KEY)
    # With nothing to show, wait a little for whoever is already loading
    if not _build_lock.acquire(timeout=0 if last_good else 5):
        return last_good
    try:
        data = cache.get(FRESH_KEY)
        if data:
            return data
        data = build_bracket()
        if data:
            data['as_of'] = int(time.time())
            cache.set(LAST_GOOD_KEY, data, timeout=7 * 86400)
        elif last_good:
            data = {**last_good, 'stale': True}
        if data:
            cache.set(FRESH_KEY, data, timeout=FRESH_SECONDS)
        return data
    finally:
        _build_lock.release()


def build_bracket():
    """Build the bracket from cached Yahoo data. None if any part is missing.

    Keep Yahoo traffic low: this rebuild is cheap, and each Yahoo read below
    has its own TTL (see YahooService). Popups reuse the rosters read here.

    Returns:
        Dict with bracket, current_week, bracket_status, standings, progress
        and rosters ({week: {team_id: roster}})
    """
    try:
        yahoo = g.yahoo_service  # Use cached service instance
        bracket_svc = BracketService()

        # Parallelize initial data fetching
        with ThreadPoolExecutor(max_workers=2) as executor:
            # Fetch standings and league info in parallel
            standings_future = executor.submit(yahoo.get_league_standings)
            info_future = executor.submit(yahoo.get_league_info)

            standings = standings_future.result()
            info = info_future.result()

        if not standings or not info:
            return None
        current_week = info['current_week']

        # Get Waffle Bowl teams (bottom 6)
        waffle_teams = bracket_svc.get_waffle_bowl_teams(standings)

        # Create bracket structure
        bracket = bracket_svc.create_bracket_structure(waffle_teams, current_week)

        # Get all relevant weeks
        qf_week = bracket['rounds']['quarterfinals']['week']
        sf_week = bracket['rounds']['semifinals']['week']
        final_week = bracket['rounds']['finals']['week']

        # Determine which weeks to fetch scores for
        # Fetch ALL completed and active playoff weeks (not future weeks)
        weeks_to_fetch = []

        if current_week >= qf_week:
            weeks_to_fetch.append(qf_week)  # Always fetch QF if it has started
        if current_week >= sf_week:
            weeks_to_fetch.append(sf_week)  # Fetch SF if it has started
        if current_week >= final_week:
            weeks_to_fetch.append(final_week)  # Fetch Final if it has started

        # Live week only, per team: starters left, playing now, projected total
        progress = {}
        rosters_by_week = {}

        # Fetch scoreboards for ALL relevant weeks and update bracket incrementally
        for week in weeks_to_fetch:
            scoreboard = yahoo.get_scoreboard(week)
            if not scoreboard:
                current_app.logger.warning(f"No scoreboard for week {week}")
                return None
            # Waffle points = sum of starters' player points, all 6 rosters
            # in one call. Yahoo shows 0 team points for teams with no Yahoo
            # playoff matchup (all 6 in 2025), so team totals can't be used.
            rosters = yahoo.get_team_rosters([t['team_id'] for t in waffle_teams], week)
            # A missing team would count as 0 points and could name the
            # wrong loser, so do not build from partial data.
            if len([r for r in rosters.values() if r['players']]) < len(waffle_teams):
                current_app.logger.warning(f"Missing rosters for week {week}")
                return None
            rosters_by_week[week] = rosters
            games = week_games(week) if week == current_week else {}
            projected = week_projections(week) if games else {}
            for tid, roster in rosters.items():
                if games:
                    annotate_projections(annotate(roster['players'], games), projected)
                    progress[tid] = team_progress(roster['players'])
                scoreboard['team_scores'][tid] = {
                    'team_id': tid,
                    'points': starter_points(roster.get('players', [])),
                    'week': week,
                }
            # Update bracket with this week's results
            # This will progressively update QF, then SF, then Final
            bracket = bracket_svc.update_bracket_with_results(
                bracket, scoreboard, yahoo_service=yahoo, current_week=current_week
            )

        # Get bracket status
        bracket_status = bracket_svc.get_bracket_status(bracket, current_week)

        return {
            'bracket': bracket,
            'current_week': current_week,
            'bracket_status': bracket_status,
            'standings': standings,
            'progress': progress,
            'rosters': rosters_by_week,
        }

    except Exception as e:
        current_app.logger.error(f"Error building complete bracket: {e}")
        return None


def current_phase(data):
    """Badge for the current round, from the teams playing in it."""
    round_data = data['bracket']['rounds'].get(data['bracket_status']['current_round'], {})
    matchups = round_data.get('matchups') or [round_data.get('matchup') or {}]
    teams = [m.get(side) for m in matchups for side in ('team1', 'team2')]
    return round_phase([data['progress'][t['team_id']] for t in teams
                        if t and t['team_id'] in data['progress']])


@api.route('/bracket/refresh')
@limiter.limit("60 per minute")
def refresh_bracket():
    """Return updated bracket HTML fragment with status."""
    try:
        data = get_complete_bracket()
        if not data:
            return render_template('components/bracket.html', bracket=None, bracket_status=None)

        return render_template(
            'components/bracket.html',
            bracket=data['bracket'],
            bracket_status=data['bracket_status'],
            progress=data.get('progress', {}),
            phase=current_phase(data),
            stale=data.get('stale'),
            as_of=data.get('as_of'),
        )

    except Exception as e:
        current_app.logger.error(f"Error refreshing bracket: {e}")
        return render_template('components/bracket.html', bracket=None, bracket_status=None)


@api.route('/bracket/status')
@limiter.limit("60 per minute")
def bracket_status():
    """Return bracket status HTML fragment."""
    try:
        data = get_complete_bracket()
        if not data:
            return '<div class="text-center"><p class="text-lg">Unable to load bracket status</p></div>'

        status = data['bracket_status']
        return f'''
        <div class="flex items-center justify-center">
            <div class="text-center">
                <h2 class="text-2xl font-bold mb-2">Current Status</h2>
                <p class="text-lg">{status['message']}</p>
            </div>
        </div>
        '''
    except Exception as e:
        current_app.logger.error(f"Error fetching bracket status: {e}")
        return '<div class="text-center"><p class="text-lg">Error loading status</p></div>'


@api.route('/team/<team_id>/details')
@limiter.limit("60 per minute")
def team_details(team_id):
    """Return team details modal HTML fragment."""
    try:
        # Cached bracket data (standings, current week)
        data = get_complete_bracket()
        if not data:
            return render_template('components/team_details.html', team=None, roster=None)

        current_week = data['current_week']
        standings = data['standings']

        # Waffle teams are already loaded; any other team is one Yahoo call
        roster = data['rosters'].get(current_week, {}).get(team_id)
        if not roster:
            roster = g.yahoo_service.get_team_roster(team_id, current_week)
        if roster:
            annotate(roster['players'], week_games(current_week))

        # Find team in standings
        team = next((t for t in standings if t['team_id'] == team_id), None)

        return render_template(
            'components/team_details.html',
            team=team,
            roster=roster,
            roster_total=starter_points(roster['players']) if roster else 0.0
        )

    except Exception as e:
        current_app.logger.error(f"Error fetching team details: {e}")
        return render_template('components/team_details.html', team=None, roster=None)


@api.route('/matchup/<round_name>/<int:matchup_index>/details')
@limiter.limit("60 per minute")
def matchup_details(round_name, matchup_index):
    """Return head-to-head matchup modal HTML fragment.

    Args:
        round_name: 'qf', 'sf', or 'final'
        matchup_index: 0 or 1 (for qf/sf), ignored for final
    """
    try:
        # Cached bracket (scoreboard data); rosters are fetched below
        data = get_complete_bracket()
        if not data:
            return render_template('components/matchup_details.html', matchup=None)

        bracket = data['bracket']

        # Extract the matchup based on round_name
        matchup = None
        team1_id = None
        team2_id = None
        week = None

        if round_name == 'qf':
            matchup = bracket['rounds']['quarterfinals']['matchups'][matchup_index]
            team1_id = matchup['team1']['team_id']
            team2_id = matchup['team2']['team_id']
            week = bracket['rounds']['quarterfinals']['week']
            round_display = 'Quarterfinals'
        elif round_name == 'sf':
            matchup = bracket['rounds']['semifinals']['matchups'][matchup_index]
            if not matchup.get('team1') or not matchup.get('team2'):
                return '<div class="text-center py-8"><p class="text-gray-600">Matchup not yet determined</p></div>'
            team1_id = matchup['team1']['team_id']
            team2_id = matchup['team2']['team_id']
            week = bracket['rounds']['semifinals']['week']
            round_display = 'Semifinals'
        elif round_name == 'final':
            matchup = bracket['rounds']['finals']['matchup']
            if not matchup.get('team1') or not matchup.get('team2'):
                return '<div class="text-center py-8"><p class="text-gray-600">Matchup not yet determined</p></div>'
            team1_id = matchup['team1']['team_id']
            team2_id = matchup['team2']['team_id']
            week = bracket['rounds']['finals']['week']
            round_display = 'Waffle Bowl Final'
        else:
            return '<div class="text-center py-8"><p class="text-gray-600">Invalid round</p></div>'

        # Same rosters as the bracket scores, so the totals always agree
        rosters = data['rosters'].get(week, {})
        team1_roster = rosters.get(team1_id)
        team2_roster = rosters.get(team2_id)

        # Projections and players left only make sense while the week is played
        is_current = week == data['current_week'] and not matchup.get('loser')
        games = week_games(week)
        projected = week_projections(week) if is_current else {}
        for roster in (team1_roster, team2_roster):
            if roster:
                annotate_projections(annotate(roster['players'], games), projected)

        # Override roster names with actual team names from matchup
        if team1_roster:
            team1_roster['name'] = matchup['team1']['name']
        if team2_roster:
            team2_roster['name'] = matchup['team2']['name']

        # Calculate total points (starters only) from rosters
        def calculate_total(roster):
            if not roster or 'players' not in roster:
                return 0.0
            return starter_points(roster['players'])

        team1_points = calculate_total(team1_roster)
        team2_points = calculate_total(team2_roster)

        # Determine game status
        current_week = data['current_week']
        started = team1_points > 0 or team2_points > 0 or any(
            p.get('game_state') in ('in', 'post')
            for r in (team1_roster, team2_roster) if r for p in starters(r['players']))

        # Game status: 'final', 'live', or 'unstarted'
        if current_week and week:
            # A loser is only set once Yahoo marks the week's games finished
            if current_week > week or matchup.get('loser'):
                game_status = 'final'
            elif current_week == week and started:
                game_status = 'live'
            else:
                game_status = 'unstarted'
        else:
            game_status = 'live'  # Default if we can't determine

        progress = [team_progress(r['players']) if is_current and games and r else None
                    for r in (team1_roster, team2_roster)]

        # Prepare matchup data
        matchup_data = {
            'round_name': round_display,
            'week': week,
            'game_status': game_status,
            'team1_points': team1_points or 0.0,
            'team2_points': team2_points or 0.0,
            'team1_progress': progress[0],
            'team2_progress': progress[1],
            'phase': round_phase([pr for pr in progress if pr]),
        }

        return render_template(
            'components/matchup_details.html',
            matchup=matchup_data,
            team1_roster=team1_roster,
            team2_roster=team2_roster,
            rows=pair_lineups(team1_roster['players'], team2_roster['players'])
            if team1_roster and team2_roster else None
        )

    except Exception as e:
        current_app.logger.error(f"Error fetching matchup details: {e}")
        import traceback
        traceback.print_exc()
        return '<div class="text-center py-8"><p class="text-gray-600">Error loading matchup</p></div>'
