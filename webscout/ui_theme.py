"""WebScout's small, accessible visual theme system for Streamlit."""

THEMES = {
    "Light": {
        "background": "#F4F7FB", "surface": "#FFFFFF", "surface_alt": "#EEF2F8",
        "text": "#172033", "muted": "#637083", "border": "#E1E7F0",
        "accent": "#2563EB", "accent_hover": "#1D4ED8", "accent_soft": "#EAF1FF", "accent_text": "#FFFFFF",
        "hero_start": "#FFFFFF", "hero_end": "#EAF1FF", "shadow": "0 12px 34px rgba(20, 39, 75, .07)",
    },
    "Dark": {
        "background": "#0B1220", "surface": "#111C2E", "surface_alt": "#18263A",
        "text": "#EDF3FB", "muted": "#9AABC0", "border": "#29384D",
        "accent": "#7AA7FF", "accent_hover": "#9AB9FF", "accent_soft": "#172B4D", "accent_text": "#0B1220",
        "hero_start": "#142238", "hero_end": "#1A3152", "shadow": "0 14px 36px rgba(0, 0, 0, .22)",
    },
    "Ocean Blue": {
        "background": "#EEF7FB", "surface": "#FFFFFF", "surface_alt": "#E2F2F7",
        "text": "#102B3A", "muted": "#527080", "border": "#CDE2EA",
        "accent": "#087EAA", "accent_hover": "#06688D", "accent_soft": "#DFF3FA", "accent_text": "#FFFFFF",
        "hero_start": "#FFFFFF", "hero_end": "#DDF2F8", "shadow": "0 12px 34px rgba(8, 75, 102, .08)",
    },
    "Emerald": {
        "background": "#F1F7F2", "surface": "#FFFFFF", "surface_alt": "#E7F1E8",
        "text": "#183326", "muted": "#617669", "border": "#D5E4D7",
        "accent": "#198754", "accent_hover": "#146C43", "accent_soft": "#E3F4E8", "accent_text": "#FFFFFF",
        "hero_start": "#FFFFFF", "hero_end": "#E2F2E5", "shadow": "0 12px 34px rgba(24, 78, 45, .07)",
    },
}


def build_theme_css(theme_name: str = "Light") -> str:
    """Return the app-wide CSS for a named theme; unknown names fall back to Light."""
    palette = THEMES.get(theme_name, THEMES["Light"])
    return f"""
    <style>
    :root {{
      --ws-bg: {palette['background']}; --ws-surface: {palette['surface']};
      --ws-surface-alt: {palette['surface_alt']}; --ws-text: {palette['text']};
      --ws-muted: {palette['muted']}; --ws-border: {palette['border']};
      --ws-accent: {palette['accent']}; --ws-accent-hover: {palette['accent_hover']};
      --ws-accent-soft: {palette['accent_soft']}; --ws-accent-text: {palette['accent_text']}; --ws-shadow: {palette['shadow']};
    }}
    html, body, [data-testid="stAppViewContainer"] {{
      background: var(--ws-bg) !important; color: var(--ws-text) !important;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    [data-testid="stHeader"] {{ background: transparent !important; }}
    [data-testid="stMain"] {{ background: var(--ws-bg) !important; }}
    .block-container {{ max-width: 1480px; padding-top: 1.45rem; padding-bottom: 3rem; }}
    [data-testid="stSidebar"] {{ background: var(--ws-surface) !important; border-right: 1px solid var(--ws-border); }}
    [data-testid="stSidebar"] > div {{ background: var(--ws-surface) !important; }}
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] label {{ color: var(--ws-text) !important; }}
    h1, h2, h3, h4, p, label, [data-testid="stMarkdownContainer"] {{ color: var(--ws-text); }}
    .ws-hero {{
      position: relative; overflow: hidden; padding: 1.65rem 1.85rem;
      border: 1px solid var(--ws-border); border-radius: 22px;
      background: linear-gradient(118deg, {palette['hero_start']} 0%, {palette['hero_end']} 100%);
      box-shadow: var(--ws-shadow); margin: .25rem 0 1.35rem;
    }}
    .ws-hero:after {{
      content: ""; position: absolute; width: 240px; height: 240px; right: -75px; top: -130px;
      border-radius: 50%; background: var(--ws-accent); opacity: .08;
    }}
    .ws-brand-row {{ display:flex; align-items:center; gap:.8rem; margin-bottom:.65rem; }}
    .ws-mark {{
      width: 42px; height: 42px; border-radius: 13px; display:flex; align-items:center;
      justify-content:center; color:var(--ws-accent-text); font-size:1.25rem; font-weight:800;
      background: linear-gradient(145deg, var(--ws-accent), var(--ws-accent-hover));
      box-shadow: 0 7px 18px color-mix(in srgb, var(--ws-accent) 25%, transparent);
    }}
    .ws-eyebrow {{ color:var(--ws-accent) !important; font-size:.69rem; font-weight:800;
      letter-spacing:.14em; text-transform:uppercase; margin:0; }}
    .ws-hero h1 {{ color:var(--ws-text) !important; font-size:clamp(1.9rem, 3vw, 2.55rem);
      letter-spacing:-.045em; line-height:1.08; margin:.1rem 0 .55rem; font-weight:800; }}
    .ws-hero p {{ color:var(--ws-muted) !important; font-size:1rem; max-width:780px; margin:0; line-height:1.65; }}
    .ws-hero-meta {{ display:flex; flex-wrap:wrap; gap:.55rem; margin-top:1.05rem; }}
    .ws-chip {{ display:inline-flex; align-items:center; gap:.35rem; padding:.32rem .68rem;
      border-radius:999px; background:var(--ws-accent-soft); color:var(--ws-accent);
      border:1px solid var(--ws-border); font-size:.72rem; font-weight:700; }}
    .ws-section-kicker {{ color:var(--ws-accent) !important; text-transform:uppercase;
      font-size:.7rem; letter-spacing:.13em; font-weight:800; margin-bottom:.25rem; }}
    [data-testid="stMetric"] {{
      background:var(--ws-surface) !important; border:1px solid var(--ws-border) !important;
      border-radius:15px !important; padding:15px 16px !important; box-shadow:var(--ws-shadow);
    }}
    [data-testid="stMetricLabel"] {{ color:var(--ws-muted) !important; font-weight:650; }}
    [data-testid="stMetricValue"] {{ color:var(--ws-text) !important; font-weight:800; }}
    [data-testid="stMetricDelta"] {{ font-weight:650; }}
    [data-testid="stAlert"] {{ border-radius:13px !important; border:1px solid var(--ws-border); }}
    [data-testid="stExpander"] {{ background:var(--ws-surface) !important; border:1px solid var(--ws-border) !important; border-radius:13px !important; }}
    [data-testid="stExpander"] summary, [data-testid="stExpander"] summary:hover {{ color:var(--ws-text) !important; }}
    [data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea,
    [data-testid="stNumberInput"] input, [data-testid="stSelectbox"] > div > div,
    [data-testid="stMultiSelect"] > div > div {{
      background:var(--ws-surface) !important; color:var(--ws-text) !important;
      border-color:var(--ws-border) !important; border-radius:10px !important;
    }}
    [data-testid="stTextArea"] textarea::placeholder, input::placeholder {{ color:var(--ws-muted) !important; opacity:.8; }}
    [data-testid="stButton"] button, [data-testid="stDownloadButton"] button {{
      border-radius:10px !important; font-weight:700 !important; transition:all .16s ease;
      border-color:var(--ws-border) !important;
    }}
    [data-testid="stButton"] button[kind="primary"] {{
      background:var(--ws-accent) !important; color:var(--ws-accent-text) !important; border:1px solid var(--ws-accent) !important;
      box-shadow:0 5px 14px color-mix(in srgb, var(--ws-accent) 22%, transparent);
    }}
    [data-testid="stButton"] button:hover, [data-testid="stDownloadButton"] button:hover {{
      border-color:var(--ws-accent) !important; transform:translateY(-1px);
    }}
    [data-testid="stTabs"] [data-baseweb="tab-list"] {{
      gap:.35rem; border-bottom:1px solid var(--ws-border);
    }}
    [data-testid="stTabs"] button[role="tab"] {{
      color:var(--ws-muted) !important; border-radius:9px 9px 0 0; font-weight:650;
    }}
    [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {{
      color:var(--ws-accent) !important; border-bottom:2px solid var(--ws-accent) !important;
    }}
    [data-testid="stDataFrame"], [data-testid="stTable"] {{
      border:1px solid var(--ws-border); border-radius:12px; overflow:hidden;
    }}
    [data-testid="stCode"], pre, code {{ border-radius:10px !important; }}
    hr {{ border-color:var(--ws-border) !important; }}
    [data-testid="stCaptionContainer"] p, .stCaption {{ color:var(--ws-muted) !important; }}
    [data-testid="stProgress"] > div > div {{ background:var(--ws-accent) !important; }}
    @media (max-width: 760px) {{
      .block-container {{ padding:1rem .8rem 2rem; }}
      .ws-hero {{ padding:1.25rem; border-radius:16px; }}
      .ws-hero h1 {{ font-size:1.85rem; }}
      [data-testid="stMetric"] {{ padding:11px !important; }}
    }}
    </style>
    """


THEME_NAMES = tuple(THEMES.keys())
