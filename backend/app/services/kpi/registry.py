"""The metric list: title, unit, formula, date basis (shown behind each metric's help button) and access.

The dashboard (failures, activities, everyone's hours) is for those whose analytics scope is wider than their own
reports: EXPERT (own groups), MANAGEMENT and AUDITOR. A USER has `report.analytics` with scope OWN, which opens only the
two figures about himself (2026-12-31)."""
from dataclasses import dataclass

from app.core.errors import DomainError
from app.core.permissions import Capability as C, Principal, Scope

DASHBOARD_SCOPES = (Scope.GROUPS, Scope.ALL)
OWN_SCOPES = (Scope.OWN, *DASHBOARD_SCOPES)


@dataclass(frozen=True)
class Metric:
    key: str
    title_fa: str
    unit: str  # count | minutes (operating minutes) | ratio (a quotient; a share is 0..1)
    formula_fa: str
    date_basis_fa: str
    provisional: bool = False
    scopes: tuple[Scope, ...] = DASHBOARD_SCOPES


METRICS: tuple[Metric, ...] = (
    Metric("failures", "تعداد خرابی", "count", "تعداد توقف‌ها", "شروع توقف"),
    Metric("stop_to_restore", "توقف تا رفع (میانگین و میانه)", "minutes",
           "ساعت کاری هر توقف بسته، از شروع تا راه‌اندازی", "پایان توقف"),
    Metric("open_stops", "توقف‌های باز", "count", "تعداد توقف‌های باز و عمر قدیمی‌ترین", "لحظهٔ مشاهده"),
    Metric("availability", "دسترس‌پذیری", "ratio",
           "(زمان کاری کل − توقف) ÷ زمان کاری کل؛ زمان کاری کل = تعداد تجهیزات فعال × ساعت کاری بازه",
           "بخش داخل بازه، تا پایان روز قبل", provisional=True),
    Metric("mtbf", "فاصلهٔ بین خرابی‌ها (MTBF)", "minutes", "(زمان کاری کل − توقف) ÷ تعداد خرابی تجهیزات فعال",
           "بخش داخل بازه، تا پایان روز قبل", provisional=True),
    Metric("failures_per_equipment", "خرابی به ازای هر تجهیز", "ratio",
           "خرابی تجهیزات فعال گروه ÷ تعداد تجهیزات فعال گروه", "شروع توقف، تا پایان روز قبل"),
    Metric("top_equipment", "تجهیزات پرخرابی", "count", "تجهیزات با بیشترین توقف", "شروع توقف"),
    Metric("causes", "فراوانی علت", "count", "فقط علت اصلی هر توقف", "شروع توقف"),
    Metric("sessions_per_stop", "میانگین نشست تا راه‌اندازی", "count",
           "نشست‌های توقف‌های بسته ÷ تعداد توقف‌های بسته", "پایان توقف"),
    Metric("single_session_share", "رفع در یک نشست", "ratio",
           "توقف‌های بسته با دقیقاً یک نشست ÷ توقف‌های بسته", "پایان توقف"),
    Metric("top_stops", "توقف‌های پرتعمیر", "count", "توقف‌های با بیشترین نشست کاری", "شروع توقف"),
    Metric("report_counts", "تعداد گزارش‌ها", "count",
           "گزارش‌های خرابی، پایش، موضوعی، درخواست متریال و سایر (انواع قدیمی)", "تاریخ گزارش"),
    Metric("repair_sessions", "نشست‌های تعمیر", "count",
           "گزارش‌های خرابی متصل به توقف، دارای پایان و دست‌کم یک نفر", "تاریخ گزارش"),
    Metric("requested_parts", "تجهیزات پرمصرف در درخواست قطعه", "count",
           "تعداد ردیف‌های قطعه در درخواست‌های متریالِ دارای تجهیز (نه تعداد درخواست)", "تاریخ درخواست"),
    Metric("labor_hours", "ساعت کار", "minutes",
           "جمع نفر-دقیقهٔ ثبت‌شده، به تفکیک خرابی، پایش و سایر؛ سرویس دوره‌ای در آن نیست", "تاریخ گزارش"),
    Metric("my_hours", "ساعت کار من", "minutes",
           "دقیقه‌های ثبت‌شدهٔ خودم، در گروه‌های عضو و غیرعضو؛ سرویس دوره‌ای در آن نیست", "تاریخ گزارش", scopes=OWN_SCOPES),
    Metric("my_reports", "گزارش‌های ثبت‌شدهٔ من", "count", "گزارش‌هایی که خودم ثبت کرده‌ام", "تاریخ گزارش", scopes=OWN_SCOPES),
)


def allowed(principal: Principal, metric: Metric) -> bool:
    return principal.scope(C.REPORT_ANALYTICS) in metric.scopes


def require(principal: Principal, *keys: str) -> None:
    by_key = {m.key: m for m in METRICS}
    if not all(allowed(principal, by_key[k]) for k in keys):
        raise DomainError("forbidden", 403)
