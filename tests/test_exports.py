import csv
import io

import pytest

from webscout.exports import records_to_csv, records_to_tsv


@pytest.mark.parametrize("exporter,delimiter", [(records_to_csv, ","), (records_to_tsv, "\t")])
def test_delimited_exports_round_trip_multiline_ocr_quotes_unicode_and_nested_values(exporter, delimiter):
    records = [
        {
            "title": "Somalia economic report",
            "ocr_text": 'Line one\nLine two with "quoted text"\nآخر سطر',
            "notes": "column, separator\tand tab",
            "metadata": {"page": 2, "languages": ["eng", "ara"]},
            "empty": "",
            "missing": None,
        },
        {"title": "Second record", "ocr_text": "Single line", "extra": "new column"},
    ]
    exported = exporter(records)
    parsed = list(csv.DictReader(io.StringIO(exported, newline=""), delimiter=delimiter))
    assert len(parsed) == 2
    assert parsed[0]["title"] == records[0]["title"]
    assert parsed[0]["ocr_text"] == records[0]["ocr_text"]
    assert parsed[0]["notes"] == records[0]["notes"]
    assert parsed[0]["metadata"] == '{"languages": ["eng", "ara"], "page": 2}'
    assert parsed[0]["empty"] == ""
    assert parsed[0]["missing"] == ""
    assert parsed[1]["extra"] == "new column"


def test_delimited_export_rejects_invalid_delimiter():
    from webscout.exports import records_to_delimited

    with pytest.raises(ValueError, match="exactly one character"):
        records_to_delimited([{"a": "b"}], delimiter="||")


def test_empty_export_is_empty_string():
    assert records_to_csv([]) == ""
    assert records_to_tsv([]) == ""
