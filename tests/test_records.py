from webscout.records import extract_repeated_records

HTML = """
<html><body><main>
<article class="result"><h2><a href="/item/1">Climate Research Fellowship</a></h2><p>Organization: Green Institute</p><p>Location: Nairobi</p><p>Deadline: 30 June 2027</p><p>A research programme supporting climate policy analysis across Africa.</p></article>
<article class="result"><h2><a href="/item/2">Food Systems Research Grant</a></h2><p>Organization: Development Centre</p><p>Location: Kampala</p><p>Deadline: 15 July 2027</p><p>A grant supporting research on resilient food systems and agriculture.</p></article>
<article class="result"><h2><a href="/item/3">Digital Public Goods Award</a></h2><p>Organization: Open Technology Lab</p><p>Location: Remote</p><p>Deadline: 1 August 2027</p><p>An award for open and reusable digital public infrastructure.</p></article>
</main></body></html>
"""

def test_extracts_generic_repeated_records_with_provenance():
    records = extract_repeated_records(HTML, "https://example.org/catalog")
    assert len(records) == 3
    assert records[0]["title"] == "Climate Research Fellowship"
    assert records[0]["url"] == "https://example.org/item/1"
    assert records[0]["organization"] == "Green Institute"
    assert records[0]["location"] == "Nairobi"
    assert records[0]["source_url"] == "https://example.org/catalog"
    assert records[0]["evidence_text"] and records[0]["evidence_hash"] and records[0]["record_id"]

def test_supports_user_defined_field_aliases():
    records = extract_repeated_records(HTML, "https://example.org/catalog", schema={"closing_date": ["deadline"]})
    assert records[0]["closing_date"] == "30 June 2027"

def test_returns_no_records_for_non_repeated_page():
    html = "<html><body><h1>One report</h1><p>A single page with no repeated records.</p></body></html>"
    assert extract_repeated_records(html, "https://example.org/report") == []

def test_enforces_safe_limits():
    import pytest
    with pytest.raises(ValueError):
        extract_repeated_records(HTML, "https://example.org", min_records=1)
    assert len(extract_repeated_records(HTML, "https://example.org", max_records=2)) == 2
