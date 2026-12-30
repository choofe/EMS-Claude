"""redesign-parts-form: the main measure units

Revision ID: e4a7c2b9d610
Revises: d2f6b8a4c571
Create Date: 2026-12-27

Data only. A unit that already exists (same comparison key) is left as it is. The downgrade removes the units listed
here only while nothing references them.
"""
from alembic import op
import sqlalchemy as sa

revision = "e4a7c2b9d610"
down_revision = "d2f6b8a4c571"
branch_labels = None
depends_on = None

# (name, comparison key as `fold_text` computes it)
UNITS = (("عدد", "عدد"), ("بسته", "بسته"), ("متر", "متر"), ("سانتی\u200cمتر", "سانتیمتر"),
         ("متر مربع", "مترمربع"), ("لیتر", "لیتر"), ("کیلوگرم", "کیلوگرم"), ("گرم", "گرم"))


def upgrade() -> None:
    bind = op.get_bind()
    for name, key in UNITS:
        bind.execute(sa.text(
            "INSERT INTO units (name, name_key) SELECT CAST(:n AS VARCHAR(30)), CAST(:k AS VARCHAR(60)) "
            "WHERE NOT EXISTS (SELECT 1 FROM units WHERE name_key = :k)"), {"n": name, "k": key})


def downgrade() -> None:
    bind = op.get_bind()
    for _, key in UNITS:
        bind.execute(sa.text(
            "DELETE FROM units WHERE name_key = :k "
            "AND NOT EXISTS (SELECT 1 FROM parts WHERE parts.unit_id = units.id) "
            "AND NOT EXISTS (SELECT 1 FROM report_parts WHERE report_parts.unit_id = units.id)"), {"k": key})
