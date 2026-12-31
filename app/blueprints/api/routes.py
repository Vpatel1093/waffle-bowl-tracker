"""API blueprint routes for HTMX endpoints."""
from flask import render_template, current_app, g
from app.blueprints.api import api
from app import limiter, cache
from app.services.yahoo_service import YahooService
from app.services.bracket_service import BracketService
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from app.services.lineup import pair_lineups, starter_points, starters, team_progress
from app.services.nfl_games import annotate, fetch_week_games
from app.services.projections import annotate_projections, fetch_projections
from app.services.yahoo_service import nfl_season_for


def week_games(week):
    """ESPN game state by team for a week of this season (no Yahoo calls)."""
    return fetch_week_games(nfl_season_for(date.today()), week)


def week_projections(week):
    """Projected points by player for a week of this season (no Yahoo calls)."""
    return fetch_projections(nfl_season_for(date.today()), week)


@cache.memoize(timeout=30)
def get_complete_bracket():
    """Build the bracket from cached Yahoo data.

    Keep Yahoo traffic low: this rebuild is cheap, and each Yahoo read below
    has its own TTL (see YahooService). Rosters are not prefetched; popups
    fetch the one or two they need on demand.

    Returns:
        Dict with bracket, current_week, bracket_status and standings
    """
    try:
        yahoo = g.yahoo_service  # Use cached service instance
        bracket_svc = BracketService()

        # Parallelize initial data fetching
        with ThreadPoolExecutor(max_workers=2) as executor:
            # Fetch standings and current week in parallel
            standings_future = executor.submit(yahoo.get_league_standings)
            current_week_future = executor.submit(yahoo.get_current_week)

            standings = standings_future.result()
            current_week = current_week_future.result()

        if not standings:
            return None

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

        # Fetch scoreboards for ALL relevant weeks and update bracket incrementally
        for week in weeks_to_fetch:
            scoreboard = yahoo.get_scoreboard(week)
            if scoreboard:
                # Waffle points = sum of starters' player points, all 6 rosters
                # in one call. Yahoo shows 0 team points for teams with no Yahoo
                # playoff matchup (all 6 in 2025), so team totals can't be used.
                rosters = yahoo.get_team_rosters([t['team_id'] for t in waffle_teams], week)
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
        }

    except Exception as e:
        current_app.logger.error(f"Error building complete bracket: {e}")
        return None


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

        # On demand, cached per team and week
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

        # On demand, cached per team and week
        team1_roster = g.yahoo_service.get_team_roster(team1_id, week)
        team2_roster = g.yahoo_service.get_team_roster(team2_id, week)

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

        # Prepare matchup data
        matchup_data = {
            'round_name': round_display,
            'week': week,
            'game_status': game_status,
            'team1_points': team1_points or 0.0,
            'team2_points': team2_points or 0.0,
            'team1_progress': team_progress(team1_roster['players'])
            if is_current and games and team1_roster else None,
            'team2_progress': team_progress(team2_roster['players'])
            if is_current and games and team2_roster else None,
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
