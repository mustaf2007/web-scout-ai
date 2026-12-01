from __future__ import annotations


def parse_record_schema(raw: str) -> dict[str, list[str]]:
    schema: dict[str, list[str]] = {}
    for line_number, line in enumerate(raw.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"Schema line {line_number} must use field_name: alias one, alias two.")
        field, aliases_raw = line.split(":", 1)
        field = field.strip()
        aliases = [part.strip() for part in aliases_raw.split(",") if part.strip()]
        if not field or not field[0].isalpha() or not field.replace("_", "").isalnum():
            raise ValueError(f"Schema line {line_number} has an invalid field name.")
        if not aliases or len(aliases) > 20 or len(field) > 60 or any(len(alias) > 100 for alias in aliases):
            raise ValueError(f"Schema line {line_number} has invalid or oversized aliases.")
        if field in schema:
            raise ValueError(f"Schema field {field!r} is repeated.")
        schema[field] = aliases
        if len(schema) > 30:
            raise ValueError("Use no more than 30 custom fields.")
    return schema
