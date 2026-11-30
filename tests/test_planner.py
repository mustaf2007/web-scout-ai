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
