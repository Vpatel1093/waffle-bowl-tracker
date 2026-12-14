from app.services.yahoo_service import ttl_for_week


def test_old_weeks_cache_a_week():
    assert ttl_for_week(12, current_week=15, live_ttl=30) == 604800


def test_last_week_caches_a_day():
    assert ttl_for_week(14, current_week=15, live_ttl=30) == 86400


def test_current_and_future_weeks_use_live_ttl():
    assert ttl_for_week(15, current_week=15, live_ttl=30) == 30
    assert ttl_for_week(16, current_week=15, live_ttl=30) == 30
