# Waffle Bowl Tracker 🧇

A Yahoo Fantasy Football losers bracket tracker where the bottom 6 teams compete to avoid last place. Built with Flask, HTMX, and Tailwind CSS.

## What is the Waffle Bowl?

The Waffle Bowl is a losers bracket where the **worst teams compete in the playoffs**. The ultimate loser earns last place and a reservation at waffle house.

### Bracket Structure (6 Teams)
- **Seeding**: Bottom 6 teams by record (worst = seed 1)
- **The Twist**: Seeds 1-2 (worst two teams) get **BYES** in Round 1
- **Week 1 (Quarterfinals)**: 3v6, 4v5
- **Week 2 (Semifinals)**: QF losers vs bye teams
- **Week 3 (Finals)**: Semifinal losers compete for LAST PLACE 🧇

## Features

- ✅ **No login required** - Public bracket viewing
- ✅ **Live score updates** - 15-second cache for near real-time scores
- ✅ **Mobile-friendly** - Responsive design with Tailwind CSS
- ✅ **Auto-refresh** - HTMX updates bracket every 60 seconds
- ✅ **Team details** - Click any team to see roster and stats

---

## Setup Guide

### Prerequisites
- Python 3.12+
- Yahoo Fantasy Football league
- Redis (optional; without `REDIS_URL` the cache lives in process memory)

### 1. Yahoo Developer App Setup

1. Go to [Yahoo Developer Apps](https://developer.yahoo.com/apps/create/)
2. Create a new app:
   - **App Name**: Waffle Bowl
   - **Description**: Yahoo Fantasy Football Waffle Bowl tracker 🧇
   - **Redirect URI**: `https://localhost:8080/auth/callback` (for local dev with Docker)
   - **API Permissions**: Fantasy Sports (Read)
   - **OAuth Client Type**: Confidential Client
3. Save your **Client ID** and **Client Secret**

### 2. Project Setup

```bash
# Clone/download the project
cd waffle-bowl-tracker

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install Redis (if not already installed)
# macOS: brew install redis
# Ubuntu: sudo apt-get install redis-server
# Windows: Download from https://github.com/microsoftarchive/redis/releases

# Start Redis
redis-server
```

### 3. Configuration

```bash
# Copy environment template
cp .env.example .env

# Edit .env and add your credentials:
# - YAHOO_CLIENT_ID (from Yahoo Developer)
# - YAHOO_CLIENT_SECRET (from Yahoo Developer)
# - LEAGUE_ID (from your Yahoo Fantasy league URL)
```

### 4. Get Yahoo League ID

1. Go to your Yahoo Fantasy Football league
2. Look at the URL: `https://football.fantasysports.yahoo.com/f1/{LEAGUE_ID}`
3. Copy the `LEAGUE_ID` and add it to `.env`

### 5. One-Time OAuth Setup

```bash
# Run the OAuth setup script
python -m app.utils.oauth_setup

# This will:
# 1. Open your browser for Yahoo authorization
# 2. Generate access tokens
# 3. Save tokens to .env file
```

**Important**: You need HTTPS for local OAuth. Use one of these methods:
- **Option A (Recommended)**: Use ngrok
  ```bash
  ngrok http 8080
  # Update YAHOO_REDIRECT_URI in .env to the ngrok HTTPS URL
  ```
- **Option B**: Use Flask's self-signed cert
  ```bash
  flask run --cert=adhoc --port=8080
  ```

### 6. Run the App

```bash
# Make sure Redis is running
redis-server

# Start the Flask app
flask run --cert=adhoc --port=8080

# Or for production mode:
gunicorn wsgi:app -b 0.0.0.0:8080
```

Visit `https://localhost:8080` to see your Waffle Bowl!

**Note:** For the easiest setup, use Docker Compose instead (see Docker section below) - just run `make dev`!

---

## Fly.io Deployment (stateless tokens)

We use a stateless token workflow. The container entrypoint writes YFPY token files from environment secrets at start, so you do not need a persistent token volume for basic deployments.

Recommended flow
1. Ensure you are logged into Fly: `flyctl auth login`
2. Push interactive OAuth tokens to Fly and deploy in one step:
   - From this repo run:
     ```
     make deploy
     ```
     This runs the helper `./scripts/tokens/push-to-fly.sh` to update Fly secrets (interactive browser step may open), then runs `flyctl deploy -a <your-fly-app-name>`.
3. Alternatively, run the helper and deploy separately:
   - `./scripts/tokens/push-to-fly.sh <your-fly-app-name>`
   - `flyctl deploy -a <your-fly-app-name>`

Local development
- To update local tokens (interactive + auto-update .env):
  - `make refresh-tokens`
    - This runs `python -m app.utils.oauth_setup` (opens browser) and writes the resulting
      YAHOO_ACCESS_TOKEN / YAHOO_REFRESH_TOKEN (and client creds when present) into the project's `.env`.
  - After updating tokens restart compose:
    - `make down && make up --build`

Notes about tokens & refresh
- YFPY will use the refresh token + client creds to obtain fresh access tokens when needed; it writes refreshed access tokens to token.json at runtime.
- With the stateless approach, runtime-updated access_tokens are ephemeral (not persisted across redeploys) because we do not mount a persistent token volume. The authoritative credential you must keep in secrets is the refresh token — on each start the entrypoint will re-create token.json from that secret.
- If a refresh token becomes invalid/expired, re-run the interactive oauth setup locally to obtain a new refresh token, then update the Fly secret (using the helper script or manually) and redeploy.

Security
- Keep YAHOO_CLIENT_ID / YAHOO_CLIENT_SECRET / YAHOO_REFRESH_TOKEN in a secrets store (Fly secrets, etc.), not in git.
- Rotate secrets if they are accidentally committed.

---

## Year-Over-Year Reusability 🔄

**The app is designed to be used season after season with minimal effort!**

### End of Season (After Playoffs)

**First, add this year's loser** to `PAST_LOSERS` in `app/services/hall_of_shame.py` (the Hall of Shame tab): both team names, both scores, and the loser's Yahoo account id (`manager_guid` in `get_league_standings()`). Do this before you destroy the app.

**For truly $0 cost in the off-season**, destroy the entire app:

```bash
# Destroy everything (app, machines, volumes)
fly apps destroy waffle-bowl-tracker --yes
```

**Why destroy instead of suspend?**
- Guarantees $0 cost (no compute, no storage)
- Clean slate for next season
- No orphaned resources to manage
- Re-authentication takes <5 minutes with the OAuth script

**Note:** You'll need to re-authenticate with Yahoo next season, but this is simple with `make refresh-tokens`.

### Start of Next Season

1. **Update your League ID** (if needed)
   - Go to your Yahoo Fantasy league
   - Check the URL for the league ID
   - Update `.env` locally:
     ```bash
     LEAGUE_ID=<new-league-id>
     ```

2. **Deploy to Fly.io**
   ```bash
   fly deploy
   ```

3. **Re-authenticate with Yahoo**
   ```bash
   # Run the manual OAuth script
   make refresh-tokens

   # Push tokens to Fly
   ./scripts/tokens/push-to-fly.sh
   ```

4. **Add the new season's Yahoo game id** to `SEASON_TO_GAME_ID` in `app/services/yahoo_service.py` (from `GET /fantasy/v2/game/nfl`). Without it, every call does an extra metadata lookup.

5. **Done!** 🧇
   - Your Waffle Bowl is live for the new season
   - Takes ~5 minutes total
   - Fresh deployment with updated config

### Why This Works

- **No database** - All data fetched fresh from Yahoo API
- **Stateless design** - Past losers are a short list in `app/services/hall_of_shame.py`; nothing else is stored
- **Auto season detection** - App detects current NFL week automatically
- **Simple redeployment** - Fresh deployment each season with updated config
- **Fast OAuth refresh** - Re-authentication takes ~5 minutes with helper scripts
- **Cost effective** - $0 in off-season, minimal compute during season

### Potential Year-Over-Year Issues

| Issue | Solution |
|-------|----------|
| League ID changed | Update `LEAGUE_ID` in `.env`, redeploy |
| Need fresh OAuth tokens | Run `make refresh-tokens`, then `./scripts/tokens/push-to-fly.sh` |
| Yahoo API changes | Update YFPY: `pip install --upgrade yfpy`, redeploy |
| Playoff weeks shifted | App auto-detects weeks, but verify bracket timing in code |

### Lessons from the 2026 season

- **Sign Yahoo's Fantasy API agreement early (August).** Approval was slow in 2026, so the season ran on cookie mode. When it is signed, note its expiry date and renew before week 15, so it cannot lapse during the bracket.
- **Cookie mode was reliable.** No failures all season at about 40 Yahoo calls a day. The cookies last about a year: if they are older than about 10 months at week 14, refresh them with `./scripts/tokens/push-cookies-to-fly.sh` before the bracket starts.
- **The app only needs to run from week 14 to week 17.** One 512 MB machine cost about $0.12 a day.
- **Check the league rules each season.** Projections use Sleeper stat lines scored with the tables in `app/services/projections.py`, and the starting slots are in `app/services/lineup.py`. Update both if the league settings change.
- **ESPN blocks `site.api.espn.com` from Fly IPs.** Use `site.web.api.espn.com` for game state (see `app/services/nfl_games.py`).
- **GitHub scheduled workflows are best effort.** The 3-hour health check ran every 4 to 12 hours in practice, and GitHub disables scheduled workflows after 60 days without repo activity. Re-enable the `Yahoo health check` workflow in the Actions tab each season.

## Yahoo cookie mode (until Yahoo approves the app)

Since mid-2026 Yahoo returns 403 "This application is not authorized" to OAuth apps that do not have Fantasy API approval. Until approval, the app can read the same data from Yahoo's read-only web API with a signed-in browser's cookies.

- Set `YAHOO_COOKIES` to the `A1`, `A3`, `T` and `Y` cookies of a Yahoo login, as one `Cookie` header. With it set, the OAuth files are not used.
- The cookies last about a year. They give access to the whole Yahoo account, so use an account you do not mind sharing with the server.
- To copy them from a Chrome that runs with `--remote-debugging-port=9333` and is signed in to Yahoo:
  ```
  ./scripts/tokens/push-cookies-to-fly.sh
  ```
  The value goes to Fly through stdin and is never printed. Fly restarts the app with the new secret.
- When Yahoo approves the app, run `flyctl secrets unset YAHOO_COOKIES` to go back to OAuth.
- `/health/yahoo` returns 503 when the app cannot read Yahoo. The `Yahoo health check` GitHub workflow calls it every 3 hours. A failed run sends the repo owner an email, which usually means the cookies need a refresh.

This is not an official API. It can stop working without notice.

---

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `YAHOO_CLIENT_ID` | Yahoo Developer app Client ID | Required |
| `YAHOO_CLIENT_SECRET` | Yahoo Developer app Client Secret | Required |
| `YAHOO_ACCESS_TOKEN` | OAuth access token (from setup) | Required |
| `YAHOO_REFRESH_TOKEN` | OAuth refresh token (from setup) | Required |
| `REDIS_URL` | Redis connection URL. Unset = in-process cache | unset |
| `YAHOO_COOKIES` | Yahoo login cookie header (`A1=..; A3=..; T=..; Y=..`). Set = cookie mode (see below) | unset |
| `SEASON` | Override the NFL season year (Jan/Feb count as the prior season) | auto |
| `LEAGUE_ID` | Yahoo Fantasy league ID | Required |
| `WAFFLE_BOWL_TEAMS` | Number of teams in bracket | `6` |
| `CACHE_LIVE_SCORES` | Live-week cache time in seconds. Higher = fewer Yahoo calls | `60` |

### Cache Strategy

- **Live scores**: 60 seconds, one Yahoo call for all 6 waffle rosters (configurable via `CACHE_LIVE_SCORES`)
- **Standings**: 15 minutes
- **Rosters and scoreboards**: live TTL for the current week, 24 hours for last week, 7 days for older weeks

**Rate Limit Math**: With 15s cache:
- 4 requests/minute × 60 minutes = 240 requests/hour
- 240 × 24 = 5,760 requests/day (well under Yahoo's 10,000/day limit)

---

## Development

### Running Tests
```bash
# Install dev dependencies
pip install pytest pytest-cov

# Run tests (no Redis or Yahoo access needed)
python -m pytest tests

# With coverage
pytest --cov=app
```

### Clear Redis Cache
```bash
# Connect to Redis
redis-cli

# Clear all cache
FLUSHALL

# Or use the built-in endpoint
curl http://localhost:8080/api/cache/clear
```

### Manual OAuth Token Refresh
If tokens expire, re-run:
```bash
python -m app.utils.oauth_setup
```

---

## Troubleshooting

### "Could not initialize Yahoo API"
- Run `python -m app.utils.oauth_setup`
- Verify `YAHOO_CLIENT_ID` and `YAHOO_CLIENT_SECRET` in `.env`
- Check that `.yf_token_store/oauth2.json` exists in your home directory

### "No bracket data available"
- Verify `LEAGUE_ID` is correct in `.env`
- Check that your league has started (current week > 0)
- Ensure Redis is running: `redis-cli ping` should return `PONG`

### Scores not updating
- Check Redis is running
- Verify `CACHE_LIVE_SCORES` setting in `.env`
- Check browser console for HTMX errors

### HTTPS required for OAuth
- Use ngrok: `ngrok http 8080`
- Or Flask adhoc SSL: `flask run --cert=adhoc`
- Update `YAHOO_REDIRECT_URI` accordingly

---

## Tech Stack

- **Backend**: Flask 3.1.0 (Python web framework)
- **Yahoo API**: YFPY 13.0.0 (Yahoo Fantasy API wrapper)
- **Frontend**: HTMX 2.0.4 (dynamic updates without JavaScript)
- **CSS**: Tailwind CSS (utility-first styling)
- **Caching**: Redis 5.2.0 (Upstash Redis on Fly.io)
- **Deployment**: Fly.io + Docker + Gunicorn
- **Persistent Storage**: Fly.io Volumes (for OAuth token refresh)

---

## Contributing

This is a personal project, but feel free to fork and customize for your league!

---

## License

MIT License - feel free to use and modify!

---

## Credits

- Built with [Claude Code](https://claude.com/claude-code)
- Yahoo Fantasy API via [YFPY](https://github.com/uberfastman/yfpy)

---

**May the odds be ever in your favor... or not. 🧇**
