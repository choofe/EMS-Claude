"""redesign-parts-lines: part lines of reports

Revision ID: c1e5f7a9d360
Revises: b4d8e2f6a931
Create Date: 2026-12-26

One new, empty table. The downgrade refuses once any line was recorded.
"""
from alembic import op
import sqlalchemy as sa

revision = "c1e5f7a9d360"
down_revision = "b4d8e2f6a931"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_parts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("report_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("part_id", sa.Integer(), nullable=True),
        sa.Column("other_name", sa.String(80), nullable=True),
        sa.Column("unit_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_report_parts"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], name="fk_report_parts_report_id_reports", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["part_id"], ["parts.id"], name="fk_report_parts_part_id_parts", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["unit_id"], ["units.id"], name="fk_report_parts_unit_id_units", ondelete="RESTRICT"),
        sa.UniqueConstraint("report_id", "position", name="uq_report_parts_position"),
        sa.UniqueConstraint("report_id", "part_id", name="uq_report_parts_part"),
        sa.CheckConstraint("(part_id IS NULL) <> (other_name IS NULL)", name=op.f("ck_report_parts_part_or_other")),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_report_parts_quantity_positive")),
    )
    op.create_index("ix_report_parts_part_id", "report_parts", ["part_id"])
    op.create_index("ix_report_parts_unit_id", "report_parts", ["unit_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":  # no write between the emptiness check and the drop
        op.execute("LOCK TABLE report_parts IN ACCESS EXCLUSIVE MODE")
    if bind.execute(sa.text("SELECT 1 FROM report_parts LIMIT 1")).first():
        raise RuntimeError("Reports have part lines; a downgrade would destroy them. Stop here.")
    op.drop_table("report_parts")
