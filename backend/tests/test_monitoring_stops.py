from datetime import datetime, timedelta, timezone

import pytest

from app.core.errors import DomainError
from app.models.failure_episode import FailureEpisode
from app.services import monitoring_stops

T = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)
H = timedelta(hours=1)


class _Db:
    """Returns the one stop the real query would pick (date-only branch)."""
    def __init__(self, stop):
        self.stop = stop

    async def execute(self, _):
        return self

    def scalar_one_or_none(self):
        return self.stop


@pytest.mark.parametrize("day,confirmed,refused", [(0, False, True), (1, False, True), (-1, False, False), (0, True, False)])
async def test_date_only_on_an_open_stop(day, confirmed, refused):
    db = _Db(FailureEpisode(started_at=T))
    call = monitoring_stops.check(db, equipment_id=1, group_id=1, event=T + 24 * day * H - 2 * H, ended=None,
                                  date_only=True, confirmed=confirmed)
    if refused:
        with pytest.raises(DomainError, match="monitoring_confirm_stopped"):
            await call
    else:
        await call
