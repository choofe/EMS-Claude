"""The time of a colleague's material request (redesign-request-atomic).

A request is dated by the server, so its event time IS its creation time, which a restricted viewer must not learn (for a
request filed with its base report it is also when the base was filed). He gets the day: the date-only placeholder of
`report_timing`, 08:00 `Asia/Tehran`. The list must filter, sort and page by that same value, or the clock time could be
bisected out of it; `listed_event_time` is the SQL side of `day_mark`."""
from datetime import datetime, time, timezone

from sqlalchemy import DateTime, and_, case, select
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import GenericFunction

from app.core.jalali import BUSINESS_TZ, to_business_time
from app.core.permissions import Capability as C, Principal, Scope
from app.models import Report, ReportType
from app.services.report_links import SERVER_DATED_KINDS
from app.services.report_timing import DATE_ONLY_HOUR


def day_mark(value: datetime) -> datetime:
    return datetime.combine(to_business_time(value).date(), time(DATE_ONLY_HOUR), tzinfo=BUSINESS_TZ).astimezone(timezone.utc)


class _sql_day_mark(GenericFunction):
    type = DateTime(timezone=True)
    name = "ems_day_mark"
    inherit_cache = True


@compiles(_sql_day_mark, "postgresql")
def _postgres(element, compiler, **kw):
    value = compiler.process(element.clauses, **kw)
    return (f"((date_trunc('day', {value} AT TIME ZONE '{BUSINESS_TZ.key}') + interval '{DATE_ONLY_HOUR} hours') "
            f"AT TIME ZONE '{BUSINESS_TZ.key}')")


@compiles(_sql_day_mark, "sqlite")
def _sqlite(element, compiler, **kw):
    # Tests only. Tehran has had no daylight saving since 2022 (+03:30, so 08:00 is 04:30 UTC); the text format is the
    # one SQLAlchemy stores, because SQLite compares date-times as text. The fraction is cut first: SQLite rounds it, which
    # would move the last millisecond before midnight into the next day.
    return f"strftime('%Y-%m-%d 04:30:00.000000', substr({compiler.process(element.clauses, **kw)}, 1, 19), '+210 minutes')"


def listed_event_time(principal: Principal):
    """The event time the list filters and sorts by: what this viewer's items show."""
    scope = principal.scope(C.LABOR_VIEW)
    if scope is Scope.ALL:
        return Report.event_datetime
    hidden = [Report.report_type_id.in_(select(ReportType.id).where(ReportType.kind.in_(SERVER_DATED_KINDS)))]
    # The same rows `report_views.can_see_all_labor` refuses.
    if scope is Scope.GROUPS:
        hidden.append(Report.group_id.not_in(sorted(principal.group_ids)))
    elif scope is Scope.OWN:
        hidden.append(Report.created_by != principal.user_id)
    return case((and_(*hidden), _sql_day_mark(Report.event_datetime)), else_=Report.event_datetime)
