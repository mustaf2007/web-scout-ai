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
