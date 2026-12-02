from webscout.discovery import discover_feed_urls, parse_feed, parse_sitemap_locations
from webscout.diagnostics import classify_http_response


def test_discovers_only_same_host_advertised_feeds():
    html = """
    <html><head>
      <link rel="alternate" type="application/rss+xml" href="/feed.xml">
      <link rel="alternate" type="application/atom+xml" href="https://other.example/feed">
      <link rel="alternate" type="text/html" href="/page">
    </head></html>
    """
    assert discover_feed_urls(html, "https://example.org/news") == ["https://example.org/feed.xml"]


def test_parses_rss_items_with_provenance():
    xml = b"""<rss version="2.0"><channel><title>Research updates</title>
    <item><title>GDP release</title><link>https://example.org/gdp</link>
    <pubDate>Mon, 01 Jan 2026 00:00:00 GMT</pubDate><description>New estimates</description></item>
    </channel></rss>"""
    record = parse_feed(xml, "https://example.org/feed.xml")
    assert record["document_type"] == "feed"
    assert record["source_url"] == "https://example.org/feed.xml"
    assert record["title"] == "Research updates"
    assert record["feed_entries"][0]["title"] == "GDP release"
    assert record["feed_entries"][0]["url"] == "https://example.org/gdp"


def test_parses_atom_entries_and_relative_links():
    xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Updates</title>
    <entry><title>Report</title><link href="/report"/><updated>2026-01-01</updated>
    <summary>Public report</summary></entry></feed>"""
    record = parse_feed(xml, "https://example.org/atom.xml")
    assert record["feed_entries"][0]["url"] == "https://example.org/report"
    assert record["feed_entries"][0]["published"] == "2026-01-01"


def test_parses_sitemap_urlset_and_index():
    urlset = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://example.org/a</loc></url></urlset>"""
    index = b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <sitemap><loc>https://example.org/child.xml</loc></sitemap></sitemapindex>"""
    assert parse_sitemap_locations(urlset) == (["https://example.org/a"], [])
    assert parse_sitemap_locations(index) == ([], ["https://example.org/child.xml"])


def test_access_diagnostics_are_explicit_and_do_not_recommend_bypass():
    category, guidance = classify_http_response(403)
    assert category == "access_restricted"
    assert "do not bypass" in guidance
    assert classify_http_response(429)[0] == "rate_limited"
    assert classify_http_response(404)[0] == "not_found"



def test_feed_reports_partial_completeness_when_entry_limit_is_reached():
    items = "".join(
        f"<item><title>Report {index}</title><link>https://example.org/{index}</link></item>"
        for index in range(201)
    )
    xml = f"<rss version='2.0'><channel><title>Updates</title>{items}</channel></rss>"
    record = parse_feed(xml, "https://example.org/feed.xml")

    assert record["entry_count"] == 200
    assert record["completeness_status"] == "partial"
    assert record["is_truncated"] is True
    assert any("200 entries" in warning for warning in record["extraction_warnings"])
