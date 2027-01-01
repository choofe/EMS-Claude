"""Single list of API routers, shared by app.main and the test app so they can never drift apart."""
from app.api import auth, dashboard, equipment, episode_lists, equipment_import, failure_episodes, failure_summary, groups, health, kpi, parts, personnel_import, personnel_import_history, report_types, reports, settings, users

API_ROUTERS = [
    health.router, auth.router, users.router, groups.router, equipment_import.router, personnel_import.router, personnel_import_history.router, equipment.router, report_types.router, settings.router,
    dashboard.router, reports.router, episode_lists.failure_types_router, episode_lists.restore_actions_router,
    failure_episodes.router, failure_summary.router,
    parts.units_router, parts.parts_router, kpi.router,
]
