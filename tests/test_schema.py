import pytest

from webscout.schema import parse_record_schema


def test_parse_record_schema_accepts_aliases_and_comments():
    assert parse_record_schema(
        "# custom fields\nclosing_date: deadline, apply by\nsector: sector, industry"
    ) == {
        "closing_date": ["deadline", "apply by"],
        "sector": ["sector", "industry"],
    }


@pytest.mark.parametrize(
    "raw",
    [
        "missing separator",
        ": alias",
        "1invalid: alias",
        "field: " + "x" * 101,
        "field: " + ", ".join(f"alias{i}" for i in range(21)),
    ],
)
def test_parse_record_schema_rejects_invalid_definitions(raw):
    with pytest.raises(ValueError):
        parse_record_schema(raw)


def test_parse_record_schema_rejects_duplicate_fields():
    with pytest.raises(ValueError, match="repeated"):
        parse_record_schema("sector: industry\nsector: market")


def test_parse_record_schema_enforces_custom_field_limit():
    raw = "\n".join(f"field{i}: alias{i}" for i in range(31))
    with pytest.raises(ValueError, match="no more than 30"):
        parse_record_schema(raw)


def test_parse_record_schema_returns_empty_mapping_for_blank_input():
    assert parse_record_schema("") == {}


from webscout.schema import parse_json_field_mapping


def test_parse_json_field_mapping_accepts_explicit_dotted_paths():
    assert parse_json_field_mapping(
        '{"indicator":"series.name","geography":"country.label","year":"period","value":"amount"}'
    ) == {
        "indicator": "series.name",
        "geography": "country.label",
        "year": "period",
        "value": "amount",
    }


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"unknown_field":"value"}',
        '{"value":""}',
        '{"value":"../private"}',
        '{"value":123}',
    ],
)
def test_parse_json_field_mapping_rejects_invalid_definitions(raw):
    with pytest.raises(ValueError):
        parse_json_field_mapping(raw)


def test_parse_json_field_mapping_returns_empty_for_blank_input():
    assert parse_json_field_mapping("") == {}
