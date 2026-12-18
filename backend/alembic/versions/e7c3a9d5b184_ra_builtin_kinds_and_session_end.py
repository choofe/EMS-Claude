"""redesign Ra: built-in report kinds, report session end, time-unknown flag

Revision ID: e7c3a9d5b184
Revises: d6b2a8c4e013
Create Date: 2026-12-18

report_types: is_system / kind / followup_mode, plus the four built-in kinds (FAILURE, MONITORING, MATERIAL_REQUEST,
TOPIC). Existing types are NOT touched (the old Minor/Major/Periodic/Inspection types stay; the Supervisor deactivates them).
reports: ended_at (end of the work session) and time_unknown. Existing reports get ended_at = event_datetime + 8 hours
(Supervisor's rule for the old test data); the "minutes <= session length" rule is applied to new reports only.
If a type with one of the four codes already exists the migration stops with a message instead of changing it.
"""
from alembic import op
import sqlalchemy as sa

revision = "e7c3a9d5b184"
down_revision = "d6b2a8c4e013"
branch_labels = None
depends_on = None

# Copy of app.core.report_kinds.SYSTEM_KINDS on purpose (a migration must not change when the application code does);
# tests/postgres/test_ra_migration_pg.py checks that the two agree.
_KINDS = (
    ("FAILURE", "خرابی", True, "OPTIONAL", "REQUIRED", "NONE"),
    ("MONITORING", "پایش", False, "REQUIRED", "OPTIONAL", "NONE"),
    ("MATERIAL_REQUEST", "درخواست متریال", False, "NONE", "NONE", "REQUIRED"),
    ("TOPIC", "موضوعی", False, "OPTIONAL", "OPTIONAL", "OPTIONAL"),
)
_KIND_LIST = ", ".join(f"'{k[0]}'" for k in _KINDS)


def upgrade() -> None:
    bind = op.get_bind()
    clash = bind.execute(sa.text("SELECT code FROM report_types WHERE code IN (" + _KIND_LIST + ")")).scalars().all()
    if clash:
        raise RuntimeError(
            f"Report type code(s) {sorted(clash)} already exist and the built-in kinds need them. Free each code first, "
            "keeping the row (and its reports): UPDATE report_types SET code = '<CODE>_OLD' WHERE code = '<CODE>'; "
            "(the API cannot change a code, and deactivating the type does not free it). Then run the upgrade again."
        )
    op.add_column("report_types", sa.Column("is_system", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("report_types", sa.Column("kind", sa.String(length=24), nullable=True))
    op.add_column("report_types", sa.Column("followup_mode", sa.String(length=16), server_default="NONE", nullable=False))
    op.create_check_constraint(op.f("ck_report_types_followup_mode_valid"), "report_types",
                               sa.text("followup_mode IN ('REQUIRED', 'OPTIONAL', 'NONE')"))
    op.create_check_constraint(op.f("ck_report_types_kind_valid"), "report_types",
                               sa.text("kind IS NULL OR kind IN (" + _KIND_LIST + ")"))
    op.create_check_constraint(op.f("ck_report_types_system_iff_kind"), "report_types",
                               sa.text("(is_system AND kind IS NOT NULL) OR (NOT is_system AND kind IS NULL)"))
    op.create_unique_constraint(op.f("uq_report_types_kind"), "report_types", ["kind"])

    types = sa.table("report_types", sa.column("code", sa.String), sa.column("name_fa", sa.String),
                     sa.column("is_failure", sa.Boolean), sa.column("is_active", sa.Boolean),
                     sa.column("is_system", sa.Boolean), sa.column("kind", sa.String), sa.column("labor_mode", sa.String),
                     sa.column("equipment_mode", sa.String), sa.column("followup_mode", sa.String))
    op.bulk_insert(types, [
        {"code": c, "name_fa": n, "is_failure": f, "is_active": True, "is_system": True, "kind": c, "labor_mode": lab,
         "equipment_mode": eq, "followup_mode": fu}
        for c, n, f, lab, eq, fu in _KINDS
    ])

    op.add_column("reports", sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reports", sa.Column("time_unknown", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.execute("UPDATE reports SET ended_at = event_datetime + interval '8 hours'")
    op.create_check_constraint(op.f("ck_reports_ended_after_start"), "reports",
                               sa.text("ended_at IS NULL OR ended_at > event_datetime"))
    op.create_check_constraint(op.f("ck_reports_time_unknown_no_end"), "reports",
                               sa.text("NOT time_unknown OR ended_at IS NULL"))


def downgrade() -> None:
    op.drop_constraint(op.f("ck_reports_time_unknown_no_end"), "reports", type_="check")
    op.drop_constraint(op.f("ck_reports_ended_after_start"), "reports", type_="check")
    op.drop_column("reports", "time_unknown")
    op.drop_column("reports", "ended_at")
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM report_types WHERE is_system AND NOT EXISTS "
                         "(SELECT 1 FROM reports WHERE reports.report_type_id = report_types.id)"))
    if bind.execute(sa.text("SELECT 1 FROM report_types WHERE is_system LIMIT 1")).first():
        raise RuntimeError("Built-in report types are used by reports; a downgrade would orphan them. Stop here.")
    op.drop_constraint(op.f("uq_report_types_kind"), "report_types", type_="unique")
    op.drop_constraint(op.f("ck_report_types_system_iff_kind"), "report_types", type_="check")
    op.drop_constraint(op.f("ck_report_types_kind_valid"), "report_types", type_="check")
    op.drop_constraint(op.f("ck_report_types_followup_mode_valid"), "report_types", type_="check")
    op.drop_column("report_types", "followup_mode")
    op.drop_column("report_types", "kind")
    op.drop_column("report_types", "is_system")
