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


def parse_json_field_mapping(raw: str) -> dict[str, str]:
    """Parse explicit JSON API output-field to dotted-source-path mappings."""
    import json

    if not raw.strip():
        return {}
    try:
        mapping = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON API field mapping must be valid JSON: {exc.msg}.") from exc
    if not isinstance(mapping, dict):
        raise ValueError("JSON API field mapping must be a JSON object.")
    if len(mapping) > 20:
        raise ValueError("Use no more than 20 JSON API field mappings.")
    allowed_fields = {
        "indicator", "indicator_code", "country", "geography", "country_code",
        "country_iso3_code", "year", "value", "unit", "observation_status",
        "decimal", "source_provider", "source_organization",
    }
    cleaned: dict[str, str] = {}
    for output_field, source_path in mapping.items():
        if output_field not in allowed_fields:
            raise ValueError(
                f"Unsupported mapped output field {output_field!r}. Allowed fields: "
                + ", ".join(sorted(allowed_fields))
            )
        if not isinstance(source_path, str) or not source_path.strip():
            raise ValueError(f"Source path for {output_field!r} must be a non-empty dotted path.")
        path_parts = source_path.strip().split(".")
        if len(source_path) > 200 or any(
            not part or len(part) > 80 or not part.replace("_", "").replace("-", "").isalnum()
            for part in path_parts
        ):
            raise ValueError(f"Source path for {output_field!r} is invalid.")
        cleaned[output_field] = source_path.strip()
    return cleaned
