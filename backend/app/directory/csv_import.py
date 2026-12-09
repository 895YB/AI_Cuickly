"""Parse and validate an org-chart CSV for the people import.

Columns (header row required, case-insensitive): email (required), full_name, title,
department, team, external_id, status. Validation is complete before anything is written, so
an import either applies fully or not at all.
"""

import csv
import io
from dataclasses import dataclass, field

from email_validator import EmailNotValidError, validate_email

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
KNOWN_COLUMNS = {"email", "full_name", "title", "department", "team", "external_id", "status"}
LIMITS = {"full_name": 200, "title": 200, "department": 120, "team": 120, "external_id": 120}


@dataclass
class RowError:
    row: int  # 1-based line number in the file, header = 1
    field: str
    message: str


@dataclass
class PersonRow:
    row: int
    email: str
    full_name: str | None
    title: str | None
    department: str | None
    team: str | None
    external_id: str | None
    status: str


@dataclass
class ParsedCsv:
    rows: list[PersonRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    unknown_columns: list[str] = field(default_factory=list)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def parse_people_csv(data: bytes) -> ParsedCsv:
    result = ParsedCsv()
    if len(data) > MAX_BYTES:
        result.errors.append(
            RowError(0, "file", f"File is larger than {MAX_BYTES // 1024 // 1024} MB.")
        )
        return result
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.errors.append(RowError(0, "file", "File must be UTF-8 encoded CSV."))
        return result

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        result.errors.append(RowError(1, "file", "The file is empty or has no header row."))
        return result
    headers = [h.strip().lower() for h in reader.fieldnames]
    reader.fieldnames = headers
    if "email" not in headers:
        result.errors.append(RowError(1, "email", "A header named 'email' is required."))
        return result
    result.unknown_columns = sorted(set(headers) - KNOWN_COLUMNS - {""})

    seen: dict[str, int] = {}
    for index, raw in enumerate(reader, start=2):
        if index - 1 > MAX_ROWS:
            result.errors.append(RowError(index, "file", f"More than {MAX_ROWS} rows."))
            break
        if not any((v or "").strip() for k, v in raw.items() if k):
            continue  # blank line
        email_raw = _clean(raw.get("email"))
        if not email_raw:
            result.errors.append(RowError(index, "email", "Email is required."))
            continue
        try:
            email = validate_email(email_raw, check_deliverability=False).normalized
        except EmailNotValidError:
            result.errors.append(
                RowError(index, "email", f"'{email_raw[:80]}' is not a valid email.")
            )
            continue
        key = email.lower()
        if key in seen:
            result.errors.append(RowError(index, "email", f"Duplicate of row {seen[key]}."))
            continue
        seen[key] = index

        values = {name: _clean(raw.get(name)) for name in LIMITS}
        too_long = [
            name
            for name, limit in LIMITS.items()
            if values[name] and len(values[name] or "") > limit
        ]
        for name in too_long:
            result.errors.append(RowError(index, name, f"Longer than {LIMITS[name]} characters."))
        status = (_clean(raw.get("status")) or "active").lower()
        if status not in ("active", "inactive"):
            result.errors.append(
                RowError(index, "status", "Status must be 'active' or 'inactive'.")
            )
        if too_long or status not in ("active", "inactive"):
            continue
        result.rows.append(
            PersonRow(
                row=index,
                email=email,
                full_name=values["full_name"],
                title=values["title"],
                department=values["department"],
                team=values["team"],
                external_id=values["external_id"],
                status=status,
            )
        )
    return result
