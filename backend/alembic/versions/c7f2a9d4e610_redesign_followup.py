"""redesign-followup: follow-up request and "seen and acted" mark on reports

Revision ID: c7f2a9d4e610
Revises: b9e5d2f8a074
Create Date: 2026-12-24

Reports of a type whose followup_mode is REQUIRED (material requests) are flagged as asking for follow-up. The downgrade
refuses while any mark exists or any author's own (optional) request would be lost.
"""
from alembic import op
import sqlalchemy as sa

revision = "c7f2a9d4e610"
down_revision = "b9e5d2f8a074"
branch_labels = None
depends_on = None

_CHECK = ("(followup_done_at IS NULL AND followup_done_by IS NULL) OR "
          "(followup_done_at IS NOT NULL AND followup_done_by IS NOT NULL AND followup_requested)")


def upgrade() -> None:
    op.add_column("reports", sa.Column("followup_requested", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("reports", sa.Column("followup_done_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reports", sa.Column("followup_done_by", sa.Integer(), nullable=True))
    op.create_foreign_key(op.f("fk_reports_followup_done_by_users"), "reports", "users", ["followup_done_by"], ["id"],
                          ondelete="RESTRICT")
    op.create_check_constraint(op.f("ck_reports_followup_mark_valid"), "reports", _CHECK)
    op.execute("UPDATE reports SET followup_requested = TRUE WHERE report_type_id IN "
               "(SELECT id FROM report_types WHERE followup_mode = 'REQUIRED')")


def downgrade() -> None:
    lost = op.get_bind().execute(sa.text(
        "SELECT count(*) FROM reports r JOIN report_types t ON t.id = r.report_type_id "
        "WHERE r.followup_done_at IS NOT NULL OR (r.followup_requested AND t.followup_mode <> 'REQUIRED')")).scalar()
    if lost:
        raise RuntimeError(f"{lost} report(s) carry follow-up data that a downgrade would drop")
    op.drop_constraint(op.f("ck_reports_followup_mark_valid"), "reports", type_="check")
    op.drop_constraint(op.f("fk_reports_followup_done_by_users"), "reports", type_="foreignkey")
    op.drop_column("reports", "followup_done_by")
    op.drop_column("reports", "followup_done_at")
    op.drop_column("reports", "followup_requested")
