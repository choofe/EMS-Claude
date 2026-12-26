# path: backend/app/models/parts.py
"""
Consumable parts and their units (redesign-parts-lists, approved 2026-12-25).

* `Unit`: one managed list of units. A unit that a part references is never renamed or deleted (a rename from «متر» to
  «سانتی‌متر» would silently change what stored quantities mean); it is deactivated instead.
* `Part`: `group_id` NULL = the general list, usable in every group; a value limits it to one group and never changes.
  Names follow the failure-type rule: unique inside a group and among general parts (indexes), and a group part never
  repeats a general name or the reverse (service). Two groups may each have a part of one name.
* No stock, price or purchasing data, by decision.
"""
from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin

MAX_UNIT_NAME_LENGTH = 30
MAX_PART_NAME_LENGTH = 80


class Unit(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "units"
    __table_args__ = (UniqueConstraint("name_key", name="uq_units_name_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(MAX_UNIT_NAME_LENGTH), nullable=False)
    name_key: Mapped[str] = mapped_column(String(MAX_UNIT_NAME_LENGTH * 2), nullable=False)


class Part(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "parts"
    __table_args__ = (
        Index("uq_parts_common_name", "name_key", unique=True,
              postgresql_where=text("group_id IS NULL"), sqlite_where=text("group_id IS NULL")),
        Index("uq_parts_group_name", "group_id", "name_key", unique=True,
              postgresql_where=text("group_id IS NOT NULL"), sqlite_where=text("group_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id", ondelete="RESTRICT"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(MAX_PART_NAME_LENGTH), nullable=False)
    name_key: Mapped[str] = mapped_column(String(MAX_PART_NAME_LENGTH * 2), nullable=False)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id", ondelete="RESTRICT"), nullable=False, index=True)
