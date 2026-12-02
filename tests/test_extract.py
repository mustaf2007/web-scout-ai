from webscout.extract import extract_page, discover_links

HTML = '''<html><head><title>Research page</title><meta name="description" content="A useful page"><link rel="canonical" href="/canonical"></head><body><h1>Overview</h1><p>Hello <b>world</b></p><a href="/next">Next</a><a href="https://other.example/out">Other</a><table><tr><th>A</th><td>B</td></tr></table><script>bad()</script></body></html>'''


def test_extracts_content_and_metadata():
    result = extract_page(HTML, "https://example.com/start", ["title", "description", "headings", "text", "links", "tables", "canonical"])
    assert result["title"] == "Research page"
    assert result["description"] == "A useful page"
    assert result["headings"] == ["Overview"]
    assert "Hello world" in result["text"]
    assert result["canonical"] == "https://example.com/canonical"
    assert result["tables"] == [[["A", "B"]]]
    assert "bad()" not in result["text"]


def test_discovers_same_host_links_only():
    links = discover_links(HTML, "https://example.com/start")
    assert links == ["https://example.com/next"]


def test_extracts_semantic_narrative_segments_with_section_context():
    html = """<html><body>
    <h1>Funding opportunities</h1>
    <p>Programme: Research Fellowship</p>
    <p>Organization: Example Institute</p>
    <p>Deadline: 30 June 2027</p>
    <script>Programme: Fake record</script>
    <style>.hidden { display: none; }</style>
    </body></html>"""
    result = extract_page(html, "https://example.com/fellowships", ["title", "text"])
    segments = result["narrative_segments"]
    assert [item["text"] for item in segments] == [
        "Programme: Research Fellowship",
        "Organization: Example Institute",
        "Deadline: 30 June 2027",
    ]
    assert all(item["source_section"] == "Funding opportunities" for item in segments)
    assert [item["source_block"] for item in segments] == [1, 2, 3]



def test_html_extraction_reports_text_truncation():
    long_text = "A" * 30050
    html = f"<html><body><h1>Long report</h1><p>{long_text}</p></body></html>"
    result = extract_page(html, "https://example.com/long", ["text"])

    assert len(result["text"]) == 30000
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("30,000 characters" in warning for warning in result["extraction_warnings"])


def test_html_extraction_reports_link_and_table_caps():
    links = "".join(f'<a href="/item/{index}">Item {index}</a>' for index in range(205))
    tables = "".join(
        f"<table><tr><td>Table {index}</td></tr></table>" for index in range(22)
    )
    html = f"<html><body>{links}{tables}</body></html>"
    result = extract_page(html, "https://example.com/catalog", ["links", "tables"])

    assert len(result["links"]) == 200
    assert len(result["tables"]) == 20
    assert result["completeness_status"] == "partial"
    assert result["is_truncated"] is True
    assert any("200 links" in warning for warning in result["extraction_warnings"])
    assert any("20 tables" in warning for warning in result["extraction_warnings"])
