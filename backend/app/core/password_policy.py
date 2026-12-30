"""
Password policy: length and deny-list only for ordinary accounts — deliberately
NO composition rules ("one uppercase, one symbol...") since those mostly produce
predictable substitutions and support calls without adding real strength.

Exception (sub-phase Pm, Supervisor decision 2026-11-23): accounts whose role is in
STRICT_PASSWORD_ROLES (MANAGEMENT, AUDITOR) must meet a stricter rule when a person
sets their OWN password: at least STRICT_MIN_LENGTH characters with an upper-case
letter, a lower-case letter, a digit and a symbol. It is keyed on the ROLE, never on a
username. A temporary password that a manager sets for someone else follows the normal
rule (it is replaced at first sign-in).

Returns machine-readable error codes (the frontend maps them to Persian
messages), never free text:
  too_short | too_long | too_common | same_as_username | too_simple
  | needs_upper | needs_lower | needs_digit | needs_symbol   (strict rule only)
"""
import unicodedata

from app.core.common_passwords import COMMON_PASSWORDS

MAX_PASSWORD_LENGTH = 128  # also caps the cost of hashing attacker-supplied input
STRICT_PASSWORD_ROLES = frozenset({"MANAGEMENT", "AUDITOR"})
STRICT_MIN_LENGTH = 10


def requires_strict_password(role_code: str | None) -> bool:
    return role_code in STRICT_PASSWORD_ROLES


def _is_too_simple(password: str) -> bool:
    """All-identical characters, or a straight ascending/descending run (12345678, abcdefgh)."""
    if len(set(password)) == 1:
        return True
    diffs = {ord(b) - ord(a) for a, b in zip(password, password[1:])}
    return diffs in ({1}, {-1})


def validate_password(password: str, *, username: str, min_length: int, strict: bool = False) -> list[str]:
    errors: list[str] = []
    if strict:
        min_length = max(min_length, STRICT_MIN_LENGTH)
    if len(password) < min_length:
        errors.append("too_short")
    if len(password) > MAX_PASSWORD_LENGTH:
        errors.append("too_long")
    # Compatibility-normalise only for the *comparisons* (full-width "ｐａｓｓｗｏｒｄ１２３" must
    # not slip past the deny-list). The stored/hashed password is never altered.
    lowered = unicodedata.normalize("NFKC", password).lower()
    if lowered in COMMON_PASSWORDS:
        errors.append("too_common")
    if username and lowered == unicodedata.normalize("NFKC", username).lower():
        errors.append("same_as_username")
    if password and _is_too_simple(password):
        errors.append("too_simple")
    if strict:
        if not any(c.isupper() for c in password):
            errors.append("needs_upper")
        if not any(c.islower() for c in password):
            errors.append("needs_lower")
        if not any(c.isdigit() for c in password):
            errors.append("needs_digit")
        if not any(not c.isalnum() and not c.isspace() for c in password):
            errors.append("needs_symbol")
    return errors
