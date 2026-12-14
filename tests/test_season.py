from datetime import date

from app.services.yahoo_service import nfl_season_for, SEASON_TO_GAME_ID


def test_fall_months_use_calendar_year():
    assert nfl_season_for(date(2026, 9, 10)) == 2026
    assert nfl_season_for(date(2026, 12, 14)) == 2026


def test_january_and_february_belong_to_previous_season():
    # Week 17 and the playoffs run into January.
    assert nfl_season_for(date(2027, 1, 3)) == 2026
    assert nfl_season_for(date(2027, 2, 20)) == 2026


def test_offseason_spring_uses_new_year():
    assert nfl_season_for(date(2027, 3, 1)) == 2027


def test_2026_game_id_is_mapped():
    assert SEASON_TO_GAME_ID[2026] == 470
