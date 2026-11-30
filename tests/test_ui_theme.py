from webscout.ui_theme import THEMES, THEME_NAMES, build_theme_css


def test_all_themes_have_complete_design_tokens():
    required = {
        "background", "surface", "surface_alt", "text", "muted", "border",
        "accent", "accent_hover", "accent_soft", "accent_text", "hero_start", "hero_end", "shadow",
    }
    assert set(THEMES) == set(THEME_NAMES)
    for palette in THEMES.values():
        assert required <= set(palette)
        for key in required - {"shadow"}:
            assert palette[key].startswith("#")


def test_theme_css_contains_selected_palette_and_core_layout_rules():
    css = build_theme_css("Ocean Blue")
    assert "#087EAA" in css
    assert "--ws-bg:" in css
    assert ".ws-hero" in css
    assert "[data-testid=\"stSidebar\"]" in css
    assert "@media (max-width: 760px)" in css


def test_unknown_theme_falls_back_to_light():
    assert build_theme_css("not-a-theme") == build_theme_css("Light")
