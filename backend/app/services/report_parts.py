"""Part lines of a report (redesign-parts-lines): validation at creation and the read used by the report views.

Lock order inside report creation: ... -> chip list items -> parts (FOR SHARE, id order) -> units of «سایر» lines
(FOR SHARE, id order) -> sequence. A merge or delete of a part waits for us; if it won, the part is simply gone."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.normalize import clean_text
from app.models.parts import MAX_PART_NAME_LENGTH, Part, ReportPart, Unit
from app.schemas.parts import PartLineIn


async def _shared(db: AsyncSession, model, ids: set[int]) -> dict:
    if not ids:
        return {}
    rows = await db.execute(select(model).where(model.id.in_(ids)).order_by(model.id).with_for_update(read=True)
                            .execution_options(populate_existing=True))
    return {row.id: row for row in rows.scalars()}


async def plan_lines(db: AsyncSession, *batches: list[PartLineIn], group_id: int) -> list[list[dict]]:
    """The rows to store (without `report_id`), one list per report. Only general parts and parts of the reports' group
    are usable. Every batch is locked together: two passes would break the id order a merge relies on (deadlock)."""
    every = [line for batch in batches for line in batch]
    parts = await _shared(db, Part, {line.part_id for line in every if line.part_id is not None})
    units = await _shared(db, Unit, {line.unit_id for line in every if line.part_id is None})
    out = []
    for index, batch in enumerate(batches):
        try:
            out.append(_rows(batch, parts, units, group_id))
        except DomainError as error:
            if index:  # the second batch is the attached request's: the form must point at its rows
                error.extra["in_request"] = True
            raise
    return out


def _rows(lines: list[PartLineIn], parts: dict, units: dict, group_id: int) -> list[dict]:
    part_ids = [line.part_id for line in lines if line.part_id is not None]
    if len(set(part_ids)) != len(part_ids):
        raise DomainError("part_duplicate", 422)
    rows = []
    for position, line in enumerate(lines):
        other = None
        if line.part_id is not None:
            part = parts.get(line.part_id)
            if part is None or part.group_id not in (None, group_id):
                raise DomainError("part_not_found", 422, part_id=line.part_id)
            if not part.is_active:
                raise DomainError("part_inactive", 409, part_id=part.id)
            if part.unit_id != line.unit_id:  # the author typed the quantity against another unit
                raise DomainError("part_unit_changed", 409, part_id=part.id)
        else:
            unit = units.get(line.unit_id)
            if unit is None:
                raise DomainError("unit_not_found", 422)
            if not unit.is_active:
                raise DomainError("unit_inactive", 422)
            other = clean_text(line.other_name, max_length=MAX_PART_NAME_LENGTH, code="invalid_part_name")
        rows.append({"position": position, "part_id": line.part_id, "other_name": other, "unit_id": line.unit_id,
                     "quantity": line.quantity, "note": (line.note or "").strip() or None})
    return rows


async def read_lines(db: AsyncSession, report_ids: list[int]) -> dict[int, list[dict]]:
    """Lines per report, in the order entered. The caller has already decided which reports the viewer may see."""
    out: dict[int, list[dict]] = {i: [] for i in report_ids}
    if report_ids:
        stmt = (select(ReportPart, Part.name, Unit.name).join(Unit, Unit.id == ReportPart.unit_id)
                .outerjoin(Part, Part.id == ReportPart.part_id).where(ReportPart.report_id.in_(report_ids))
                .order_by(ReportPart.report_id, ReportPart.position))
        for line, part_name, unit_name in (await db.execute(stmt)).all():
            out[line.report_id].append({
                "part_id": line.part_id, "name": part_name if line.part_id is not None else line.other_name,
                "unit_id": line.unit_id, "unit_name": unit_name, "quantity": float(line.quantity), "note": line.note})
    return out
