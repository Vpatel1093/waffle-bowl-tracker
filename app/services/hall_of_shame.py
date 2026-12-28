"""Past Waffle Bowl losers. Finished seasons never change, so they live here
instead of being fetched from Yahoo. Add one entry after each final."""

# manager_guid is the Yahoo account id. Team names and team ids change between
# seasons; the account id does not, so it links an old loser to today's team.
PAST_LOSERS = [
    {
        'season': 2025,
        'team': 'Sentient Extinction',
        'points': 95.67,
        'opponent': "Dakstreet's back alright!",
        'opponent_points': 107.80,
        'manager_guid': 'XAVB7AZIWHTLTNYT6PDCJ22Q5E',
    },
    {
        'season': 2024,
        'team': "Sephiroth's Sack'n Slingers ₿",
        'points': 137.91,
        'opponent': 'Sproles Royce',
        'opponent_points': 152.94,
        'manager_guid': 'VHVKF7BJ3HZ3SI4CZESQSCBALA',
    },
    {
        'season': 2023,
        'team': 'Olave a Kupp of Charbonnet Pls',
        'points': 112.34,
        'opponent': 'Kamalas Diwali Allstars',
        'opponent_points': 139.99,
        'manager_guid': '2SBNBNGHVTLTCUUMOZF3PSWL5U',
    },
]


def losers_with_current_names(standings):
    """Past losers, newest first, with 'now' set when the team was renamed.

    'now' is None when the name is the same, the manager left the league, or
    Yahoo standings are unavailable.
    """
    names = {t['manager_guid']: t['name'] for t in standings or [] if t.get('manager_guid')}
    result = []
    for loser in sorted(PAST_LOSERS, key=lambda x: x['season'], reverse=True):
        now = names.get(loser['manager_guid'])
        result.append({**loser, 'now': now if now != loser['team'] else None})
    return result
