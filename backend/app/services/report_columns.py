"""Column registry of the reports list (Phase 7a, decision 7a.1).

One place that says which columns exist, who may ask for them, whether they are shown by default and whether the
list can be sorted by them. A future per-user column choice only has to store a subset of `key`s. Hiding a column is
COSMETIC: the API never puts into a row what the viewer may not see (see report_views), whatever columns are chosen.
"""
from dataclasses import dataclass, replace

from app.core.permissions import Capability as C, Principal, Scope


@dataclass(frozen=True)
class Column:
    key: str
    label_fa: str
    capability: C | None = None  # None = every caller who may view reports
    default_visible: bool = True
    sortable: bool = False


COLUMNS: tuple[Column, ...] = (
    Column("report_number", "شماره گزارش"),
    Column("event_datetime", "زمان رخداد", sortable=True),
    Column("report_type", "نوع گزارش"),
    Column("group", "گروه"),
    Column("equipment", "تجهیز"),
    Column("creator", "ثبت‌کننده"),
    Column("description_summary", "شرح"),
    Column("followup", "پیگیری"),
    Column("created_at", "زمان ثبت", default_visible=False, sortable=True),
    Column("my_minutes", "زمان من"),
    Column("total_minutes", "جمع زمان کار", capability=C.LABOR_VIEW, default_visible=False),
    Column("people_count", "تعداد افراد", capability=C.LABOR_VIEW, default_visible=False),
)

SORTABLE = tuple(c.key for c in COLUMNS if c.sortable)


def can_sort_by(principal: Principal, key: str) -> bool:
    """The creation time is hidden in a colleague's report for a viewer without full labor visibility (a USER). Sorting or
    paging by it would still let him recover that time (a crafted cursor can bisect it), so he may not sort by it."""
    if key not in SORTABLE:
        return False
    return key != "created_at" or principal.scope(C.LABOR_VIEW) in (Scope.ALL, Scope.GROUPS)


def columns_for(principal: Principal) -> list[Column]:
    return [replace(c, sortable=c.sortable and can_sort_by(principal, c.key))
            for c in COLUMNS if c.capability is None or principal.can(c.capability)]
