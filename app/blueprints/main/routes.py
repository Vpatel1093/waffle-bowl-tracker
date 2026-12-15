"""Main blueprint routes."""
from flask import render_template, current_app, g
from app.blueprints.main import main
from app import limiter


@main.route('/')
def index():
    """Main dashboard - no login required!"""
    return render_template('main/dashboard.html')


@main.route('/about')
def about():
    """About the Waffle Bowl."""
    return render_template('main/about.html')


@main.route('/health')
@limiter.exempt
def health():
    """Liveness check for Fly and docker-compose. Does not call Yahoo."""
    return {'status': 'ok'}


@main.route('/health/yahoo')
@limiter.exempt
def health_yahoo():
    """Yahoo reachability check for the external cron alert.

    Uses the cached league info (10 min), so a check costs at most one Yahoo
    call. A 503 usually means the Yahoo cookies have expired.
    """
    info = g.yahoo_service.get_league_info()
    if not info:
        return {'status': 'yahoo_unreachable'}, 503
    return {'status': 'ok', 'current_week': info.get('current_week')}
