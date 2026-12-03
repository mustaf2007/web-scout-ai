from webscout.planner import extract_goal_terms, score_record_relevance


def test_goal_terms_drive_deterministic_relevance_scoring():
    terms = extract_goal_terms("Collect GDP growth, inflation, population and labour force indicators")
    assert "gdp" in terms
    assert "inflation" in terms
    score, matched = score_record_relevance(
        {"title": "Somalia GDP growth and inflation", "text": "GDP rose in 2025"},
        terms,
    )
    assert score > 0
    assert "gdp" in matched
    assert "inflation" in matched


def test_relevant_url_discovery_filters_unmatched_paths_and_preserves_order():
    from webscout.planner import prioritize_discovered_urls, score_url_relevance

    urls = [
        "https://example.org/cpi-april-2025/",
        "https://example.org/somalia-gdp-2025/",
        "https://example.org/gdp-growth/",
    ]
    ranked = prioritize_discovered_urls(urls, ["gdp", "growth"], "relevant")
    assert ranked == [urls[2], urls[1]]
    assert prioritize_discovered_urls(urls, ["gdp"], "broad") == urls
    assert prioritize_discovered_urls(urls, ["gdp"], "seed_only") == []
    assert score_url_relevance(urls[1], ["gdp"])[0] == 100.0


def test_relevant_discovery_keeps_supported_documents_with_opaque_storage_urls():
    from webscout.planner import prioritize_discovered_urls

    urls = [
        "https://mof.gov.so/storage/120/annual-budget-2025.pdf",
        "https://mof.gov.so/publications/annual-budget",
        "https://mof.gov.so/storage/987/4f92a7c1.pdf",
        "https://mof.gov.so/news/unrelated-event",
        "https://mof.gov.so/storage/234/data-2024.xlsx?download=1",
    ]
    ranked = prioritize_discovered_urls(urls, ["government", "budget"], "relevant")

    assert ranked == [
        urls[0],
        urls[1],
        urls[2],
        urls[4],
    ]
    assert urls[3] not in ranked


def test_relevant_discovery_does_not_treat_unsupported_binary_as_document():
    from webscout.planner import prioritize_discovered_urls

    urls = [
        "https://example.org/storage/opaque-image.jpg",
        "https://example.org/storage/opaque-report.pdf",
    ]
    assert prioritize_discovered_urls(urls, ["budget"], "relevant") == [urls[1]]


def test_seed_only_and_broad_discovery_keep_their_existing_semantics():
    from webscout.planner import prioritize_discovered_urls

    urls = [
        "https://example.org/storage/opaque-report.pdf",
        "https://example.org/unrelated",
    ]
    assert prioritize_discovered_urls(urls, ["budget"], "seed_only") == []
    assert prioritize_discovered_urls(urls, ["budget"], "broad") == urls
