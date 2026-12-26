"""The four built-in report kinds (redesign, 2026-12-18). One definition: the tests seed from it and a PostgreSQL test
checks that the migration's seed rows say the same. Persian names are the displayed names; codes are the stored ones.

Per-situation rules of a kind (for example the stopped/restored choice of a failure report) live in the report
services, keyed on `report_types.kind`; the three modes here are only the defaults of the generic form."""
from dataclasses import dataclass


@dataclass(frozen=True)
class SystemKind:
    code: str
    name_fa: str
    is_failure: bool
    labor_mode: str
    equipment_mode: str
    followup_mode: str


SYSTEM_KINDS: tuple[SystemKind, ...] = (
    # Labor is OPTIONAL here only because the real rule depends on the equipment's failure state (episodes, later letter).
    SystemKind("FAILURE", "خرابی", True, "OPTIONAL", "REQUIRED", "NONE"),
    SystemKind("MONITORING", "پایش", False, "REQUIRED", "OPTIONAL", "NONE"),
    SystemKind("MATERIAL_REQUEST", "درخواست متریال", False, "NONE", "OPTIONAL", "REQUIRED"),
    SystemKind("TOPIC", "موضوعی", False, "OPTIONAL", "OPTIONAL", "OPTIONAL"),
)
KIND_CODES: tuple[str, ...] = tuple(k.code for k in SYSTEM_KINDS)
