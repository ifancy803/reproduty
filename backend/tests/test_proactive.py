from dataclasses import replace

from app.db import init_db
from app.proactive import guide_is_due, record_guide_sent


def test_startup_guide_is_rate_limited(test_settings):
    init_db(test_settings.db_path)
    settings = replace(
        test_settings,
        proactive_guide_enabled=True,
        guide_user_open_id="ou_test",
        guide_min_interval_hours=12,
    )
    assert guide_is_due(settings) is True
    record_guide_sent(settings)
    assert guide_is_due(settings) is False
