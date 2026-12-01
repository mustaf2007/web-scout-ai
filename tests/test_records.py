from webscout.records import extract_html_records, extract_json_records, extract_jsonld_records, extract_office_table_records, extract_pdf_table_records, extract_repeated_records, extract_table_records, extract_xml_records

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


def test_extracts_records_from_html_data_table_with_schema():
    html = """
    <table><caption>Regional indicators</caption>
    <tr><th>Country</th><th>GDP (USD)</th><th>Year</th></tr>
    <tr><td>Somalia</td><td>12.4 billion</td><td>2025</td></tr>
    <tr><td>Kenya</td><td>120 billion</td><td>2025</td></tr>
    </table>
    """
    rows = extract_table_records(html, "https://example.org/data",
                                 schema={"economy_size": ["GDP (USD)"], "reference_year": ["Year"]})
    assert len(rows) == 2
    assert rows[0]["country"] == "Somalia"
    assert rows[0]["economy_size"] == "12.4 billion"
    assert rows[0]["reference_year"] == "2025"
    assert rows[0]["extraction_method"] == "html_table"
    assert rows[0]["evidence_hash"]


def test_extracts_jsonld_object_arrays_and_maps_schema_aliases():
    html = """
    <script type="application/ld+json">
    {"@context":"https://schema.org","@graph":[
      {"@type":"Organization","name":"Green Lab","url":"https://example.org/green","areaServed":"Africa"},
      {"@type":"Organization","name":"Food Lab","url":"https://example.org/food","areaServed":"East Africa"}
    ]}
    </script>
    """
    rows = extract_jsonld_records(html, "https://example.org/catalog",
                                  schema={"operating_region": ["areaServed"]})
    assert len(rows) == 2
    assert rows[0]["title"] == "Green Lab"
    assert rows[0]["url"] == "https://example.org/green"
    assert rows[0]["operating_region"] == "Africa"
    assert rows[0]["extraction_method"] == "json_ld"


def test_combined_html_extractor_includes_multiple_record_formats():
    html = """
    <main>
      <article class="card"><h2>Item A</h2><p>Details for item A are sufficiently long to be included.</p></article>
      <article class="card"><h2>Item B</h2><p>Details for item B are sufficiently long to be included.</p></article>
      <table><tr><th>Country</th><th>Population</th></tr>
      <tr><td>Somalia</td><td>18 million</td></tr><tr><td>Kenya</td><td>55 million</td></tr></table>
    </main>
    """
    rows = extract_html_records(html, "https://example.org")
    methods = {row["extraction_method"] for row in rows}
    assert "repeated_html_structure" in methods
    assert "html_table" in methods



def test_extracts_generic_records_from_pdf_text_layer_tables_with_page_provenance():
    tables = [
        {"page": 4, "table_index": 1, "title": "Economic indicators",
         "rows": [
             ["Country", "GDP", "Year"],
             ["Somalia", "12.4 billion", "2025"],
             ["Kenya", "120 billion", "2025"],
         ]}
    ]
    rows = extract_pdf_table_records(
        tables,
        "https://example.org/report.pdf",
        schema={"economy_size": ["GDP"], "reference_year": ["Year"]},
        document_title="Economic outlook",
    )
    assert len(rows) == 2
    assert rows[0]["country"] == "Somalia"
    assert rows[0]["economy_size"] == "12.4 billion"
    assert rows[0]["reference_year"] == "2025"
    assert rows[0]["source_page"] == 4
    assert rows[0]["source_table_index"] == 1
    assert rows[0]["source_document_title"] == "Economic outlook"
    assert rows[0]["extraction_method"] == "pdf_table"
    assert rows[0]["source_url"] == "https://example.org/report.pdf"
    assert rows[0]["evidence_hash"]



def test_extracts_schema_records_from_csv_and_excel_sheets():
    tables = [
        {"rows": [["Country", "Population"], ["Somalia", "18 million"], ["Kenya", "55 million"]]},
        {"rows": [["Country", "Population"], ["Uganda", "50 million"], ["Rwanda", "14 million"]],
         "sheet_name": "East Africa"},
    ]
    rows = extract_office_table_records(
        tables, "https://example.org/data.xlsx",
        schema={"population_estimate": ["Population"]},
        document_title="Population workbook", document_type="xlsx",
    )
    assert len(rows) == 4
    assert rows[0]["country"] == "Somalia"
    assert rows[0]["population_estimate"] == "18 million"
    assert rows[2]["country"] == "Uganda"
    assert rows[2]["source_sheet"] == "East Africa"
    assert rows[0]["extraction_method"] == "xlsx_table"
    assert rows[0]["source_url"] == "https://example.org/data.xlsx"
    assert rows[0]["evidence_hash"]


def test_extracts_word_and_powerpoint_table_records_with_location():
    tables = [
        {"rows": [["Indicator", "Value"], ["GDP growth", "3.1%"], ["Inflation", "5.2%"]]},
        {"rows": [["Sector", "Share"], ["Agriculture", "65%"], ["Industry", "10%"]],
         "slide_number": 4},
    ]
    word_rows = extract_office_table_records(
        tables[:1], "https://example.org/report.docx",
        document_title="Report", document_type="docx",
    )
    slide_rows = extract_office_table_records(
        tables[1:], "https://example.org/briefing.pptx",
        document_title="Briefing", document_type="pptx",
    )
    assert word_rows[0]["indicator"] == "GDP growth"
    assert word_rows[0]["extraction_method"] == "docx_table"
    assert slide_rows[0]["sector"] == "Agriculture"
    assert slide_rows[0]["source_slide"] == 4
    assert slide_rows[0]["extraction_method"] == "pptx_table"


def test_extracts_repeated_records_from_json_api_payload():
    payload = {
        "results": [
            {"country": "Somalia", "population": 18, "year": 2025},
            {"country": "Kenya", "population": 55, "year": 2025},
            {"country": "Uganda", "population": 50, "year": 2025},
        ]
    }
    rows = extract_json_records(
        payload, "https://api.example.org/population",
        schema={"population_estimate": ["population"], "reference_year": ["year"]},
    )
    assert len(rows) == 3
    assert rows[0]["country"] == "Somalia"
    assert rows[0]["population_estimate"] == 18
    assert rows[0]["reference_year"] == 2025
    assert rows[0]["extraction_method"] == "json_array"
    assert rows[0]["source_url"] == "https://api.example.org/population"
    assert rows[0]["evidence_hash"]


def test_json_record_extractor_handles_invalid_and_bounded_input():
    assert extract_json_records("{invalid", "https://example.org/api") == []
    assert extract_json_records("x" * 2_000_001, "https://example.org/api") == []


def test_extracts_repeated_xml_elements_with_schema_and_provenance():
    xml = """<countries>
      <country code="SO"><name>Somalia</name><population>18</population><year>2025</year></country>
      <country code="KE"><name>Kenya</name><population>55</population><year>2025</year></country>
      <country code="UG"><name>Uganda</name><population>50</population><year>2025</year></country>
    </countries>"""
    rows = extract_xml_records(
        xml, "https://example.org/countries.xml",
        schema={"country_name": ["name"], "population_estimate": ["population"]},
    )
    assert len(rows) == 3
    assert rows[0]["country_name"] == "Somalia"
    assert rows[0]["population_estimate"] == "18"
    assert rows[0]["code"] == "SO"
    assert rows[0]["extraction_method"] == "xml_repeated_element"
    assert rows[0]["source_url"] == "https://example.org/countries.xml"
    assert rows[0]["evidence_hash"]


def test_xml_rejects_malformed_and_entity_declarations():
    assert extract_xml_records("<root><item></root>", "https://example.org/data.xml") == []
    assert extract_xml_records(
        '<!DOCTYPE root [<!ENTITY x "expanded">]><root><item>&x;</item><item>two</item></root>',
        "https://example.org/data.xml",
    ) == []


def test_extracts_labelled_narrative_fields_across_pdf_page_segments():
    from webscout.records import extract_narrative_records

    segments = [
        {"text": "Project: Coastal Resilience Assessment\nOrganization: Regional Research Centre", "source_page": 7},
        {"text": "Deadline: 30 September 2027\nLocation: Mogadishu"},
    ]
    rows = extract_narrative_records(
        segments,
        "https://example.org/report.pdf",
        schema={"title": ["project"], "closing_date": ["deadline"]},
        document_type="pdf",
    )
    assert len(rows) == 1
    row = rows[0]
    assert row["title"] == "Coastal Resilience Assessment"
    assert row["organization"] == "Regional Research Centre"
    assert row["closing_date"] == "30 September 2027"
    assert row["location"] == "Mogadishu"
    assert row["source_page"] == 7
    assert row["source_document_type"] == "pdf"
    assert row["review_status"] == "review_required"
    assert row["confidence"] == "medium"
    assert row["extraction_method"] == "narrative_labelled_fields"
    assert row["source_url"] == "https://example.org/report.pdf"
    assert row["evidence_hash"]


def test_extracts_word_paragraph_candidates_with_paragraph_location():
    from webscout.records import extract_narrative_records

    segments = [
        {"text": "Programme: Food Systems Innovation", "source_paragraph": 12},
        {"text": "Funder: African Development Partnership", "source_paragraph": 13},
        {"text": "Budget: USD 250,000", "source_paragraph": 14},
        {"text": "This paragraph is descriptive prose without labelled fields."},
    ]
    rows = extract_narrative_records(
        segments, "https://example.org/brief.docx",
        schema={"title": ["programme"], "organization": ["funder"], "price": ["budget"]},
        document_type="docx",
    )
    assert len(rows) == 1
    assert rows[0]["title"] == "Food Systems Innovation"
    assert rows[0]["organization"] == "African Development Partnership"
    assert rows[0]["price"] == "USD 250,000"
    assert rows[0]["source_paragraph"] == 12
    assert rows[0]["source_document_type"] == "docx"


def test_extracts_powerpoint_narrative_with_slide_location_and_no_guessing():
    from webscout.records import extract_narrative_records

    rows = extract_narrative_records(
        [
            {"text": "Country: Somalia\nIndicator: GDP growth\nValue: 3.1%", "source_slide": 5},
            {"text": "The economy is expected to expand next year."},
            {"text": "Country: Kenya\nIndicator: Inflation\nValue: 5.2%", "source_slide": 8},
        ],
        "https://example.org/briefing.pptx",
        schema={"country": ["country"], "indicator": ["indicator"], "metric_value": ["value"]},
        document_type="pptx",
    )
    assert len(rows) == 2
    assert rows[0]["country"] == "Somalia"
    assert rows[0]["metric_value"] == "3.1%"
    assert rows[0]["source_slide"] == 5
    assert rows[1]["country"] == "Kenya"
    assert rows[1]["metric_value"] == "5.2%"
    assert "forecast" not in rows[0]
    assert rows[0]["review_status"] == "review_required"


def test_narrative_extractor_ignores_unlabelled_prose_and_respects_limit():
    import pytest
    from webscout.records import extract_narrative_records

    prose = [{"text": "The economy grew strongly and investment increased over the period."}]
    assert extract_narrative_records(prose, "https://example.org/report.pdf") == []
    with pytest.raises(ValueError):
        extract_narrative_records([], "https://example.org/report.pdf", max_records=0)

def test_html_narrative_segments_keep_section_and_block_provenance():
    from webscout.records import extract_narrative_records

    rows = extract_narrative_records(
        [
            {"text": "Programme: Coastal Research Fellowship", "source_section": "Funding", "source_block": 4},
            {"text": "Organization: Example Institute", "source_section": "Funding", "source_block": 5},
            {"text": "Deadline: 30 June 2027", "source_section": "Funding", "source_block": 6},
        ],
        "https://example.org/funding",
        schema={"title": ["programme"], "date": ["deadline"]},
        document_type="html",
    )
    assert len(rows) == 1
    assert rows[0]["title"] == "Coastal Research Fellowship"
    assert rows[0]["organization"] == "Example Institute"
    assert rows[0]["date"] == "30 June 2027"
    assert rows[0]["source_section"] == "Funding"
    assert rows[0]["source_block"] == 4
    assert rows[0]["source_document_type"] == "html"
    assert rows[0]["review_status"] == "review_required"


def test_markdown_narrative_records_preserve_full_source_line_range():
    from webscout.records import extract_narrative_records

    rows = extract_narrative_records(
        [
            {
                "text": "Programme: Coastal Research Fellowship",
                "source_section": "Funding",
                "source_line": 10,
                "source_line_end": 10,
            },
            {
                "text": "Organization: Example Institute",
                "source_section": "Funding",
                "source_line": 11,
                "source_line_end": 11,
            },
        ],
        "https://example.org/funding.md",
        schema={"title": ["programme"]},
        document_type="markdown",
    )
    assert len(rows) == 1
    assert rows[0]["title"] == "Coastal Research Fellowship"
    assert rows[0]["organization"] == "Example Institute"
    assert rows[0]["source_section"] == "Funding"
    assert rows[0]["source_line"] == 10
    assert rows[0]["source_line_end"] == 11


def test_markdown_narrative_candidates_do_not_cross_heading_sections():
    from webscout.records import extract_narrative_records

    rows = extract_narrative_records(
        [
            {"text": "Programme: Coastal Research Fellowship", "source_section": "Funding", "source_line": 3, "source_line_end": 3},
            {"text": "Organization: Example Institute", "source_section": "Eligibility", "source_line": 8, "source_line_end": 8},
        ],
        "https://example.org/funding.md",
        schema={"title": ["programme"]},
        document_type="markdown",
    )
    assert rows == []
