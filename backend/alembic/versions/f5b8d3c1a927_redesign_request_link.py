"""redesign-request-link: a material request may name the report it was made from

Revision ID: f5b8d3c1a927
Revises: e4a7c2b9d610
Create Date: 2026-12-28

`reports.source_report_id`, set once at creation. The foreign key carries `group_id` too, so the database itself keeps a
request and its source in one group (report visibility is by group). The downgrade refuses once a link exists.
"""
from alembic import op
import sqlalchemy as sa

revision = "f5b8d3c1a927"
down_revision = "e4a7c2b9d610"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("source_report_id", sa.Integer(), nullable=True))
    op.create_unique_constraint("uq_reports_id_group_id", "reports", ["id", "group_id"])
    op.create_foreign_key("fk_reports_source_same_group", "reports", "reports", ["source_report_id", "group_id"],
                          ["id", "group_id"], ondelete="RESTRICT")
    op.create_check_constraint(op.f("ck_reports_source_not_self"), "reports",
                               "source_report_id IS NULL OR source_report_id <> id")
    op.create_index("ix_reports_source_report_id", "reports", ["source_report_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":  # no write between the check and the change
        op.execute("LOCK TABLE reports IN ACCESS EXCLUSIVE MODE")
    if bind.execute(sa.text("SELECT 1 FROM reports WHERE source_report_id IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Material requests are linked to source reports; a downgrade would lose the links. Stop here.")
    op.drop_index("ix_reports_source_report_id", table_name="reports")
    op.drop_constraint(op.f("ck_reports_source_not_self"), "reports", type_="check")
    op.drop_constraint("fk_reports_source_same_group", "reports", type_="foreignkey")
    op.drop_constraint("uq_reports_id_group_id", "reports", type_="unique")
    op.drop_column("reports", "source_report_id")
