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
