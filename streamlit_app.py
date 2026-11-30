from __future__ import annotations
import json
import os
import pandas as pd
import streamlit as st
from webscout.crawler import Crawler
from webscout.models import CrawlConfig
from webscout.planner import build_plan

st.set_page_config(page_title="WebScout AI", page_icon="🕸️", layout="wide")
st.markdown("""
<style>
.block-container{max-width:1420px;padding-top:2rem;padding-bottom:3rem}
.hero{padding:1.6rem 1.8rem;border:1px solid #e4e9f2;border-radius:18px;background:linear-gradient(120deg,#f8fbff,#eef4ff)}
.hero h1{font-size:2.15rem;margin:0;color:#172033}.hero p{color:#526078;margin:.45rem 0 0}
[data-testid="stMetric"]{background:#fff;border:1px solid #e7ebf2;padding:14px;border-radius:12px}
</style>
<div class="hero"><h1>WebScout AI</h1><p>Autonomous public-web data collection · Structured extraction · Source traceability</p></div>
""", unsafe_allow_html=True)

st.write("Describe the information you need, provide public website URLs, and let WebScout collect structured records.")
with st.sidebar:
    st.subheader("Crawl controls")
    max_pages = st.slider("Maximum pages", 1, 50, 10)
    max_depth = st.slider("Link depth", 0, 3, 1)
    delay = st.slider("Delay per page (seconds)", 0.5, 10.0, 1.0, 0.5)
    obey_robots = st.checkbox("Respect robots.txt", value=True, disabled=True)
    st.caption("robots.txt checks are always enabled in this release.")
    st.caption("Only public HTTP(S) pages. Private/local addresses are blocked.")

goal = st.text_area("What information should the agent collect?", placeholder="Example: Collect the title, publication date, author and summary of public research articles.", height=90)
urls_text = st.text_area("Starting URLs (one per line)", placeholder="https://example.org/research", height=110)
with st.expander("Advanced extraction fields"):
    selected_fields = st.multiselect("Fields", ["title", "description", "headings", "text", "links", "tables", "canonical", "meta"], default=["title", "description", "headings", "text"])
    selectors_raw = st.text_area("Optional CSS selectors (JSON)", value="{}", help='Example: {"publication_date":"time[datetime]","author":".author"}')

if st.button("Start collection", type="primary", use_container_width=True):
    urls = [u.strip() for u in urls_text.splitlines() if u.strip()]
    if not urls:
        st.error("Enter at least one starting URL.")
    elif len(urls) > 10:
        st.error("For this release, provide no more than 10 starting URLs per run.")
    else:
        try:
            selectors = json.loads(selectors_raw or "{}")
            if not isinstance(selectors, dict) or len(selectors) > 20 or not all(isinstance(k, str) and isinstance(v, str) and len(k) <= 60 and len(v) <= 250 for k, v in selectors.items()):
                raise ValueError("CSS selectors must be a JSON object with at most 20 short field names and selectors.")
            if "HF_TOKEN" in st.secrets and st.secrets["HF_TOKEN"]:
                os.environ["HF_TOKEN"] = str(st.secrets["HF_TOKEN"])
            if "HF_MODEL" in st.secrets and st.secrets["HF_MODEL"]:
                os.environ["HF_MODEL"] = str(st.secrets["HF_MODEL"])
            with st.spinner("Preparing extraction plan and collecting public pages…"):
                plan, planner_status = build_plan(goal or "Extract useful page information")
                if selected_fields:
                    plan.fields = selected_fields
                if selectors:
                    plan.css_selectors = selectors
                config = CrawlConfig(max_pages=max_pages, max_depth=max_depth, delay_seconds=delay, obey_robots=True)
                crawler = Crawler(config)
                records = crawler.run(urls, plan)
            st.session_state["records"] = records
            st.session_state["logs"] = crawler.logs
            st.session_state["planner_status"] = planner_status
            st.session_state["plan"] = plan.model_dump()
        except Exception as exc:
            st.error(f"Could not start collection: {exc}")

records = st.session_state.get("records", [])
if records:
    st.divider()
    st.subheader("Collection results")
    c1, c2, c3 = st.columns(3)
    c1.metric("Pages collected", len(records))
    c2.metric("Unique source URLs", len({r.get("source_url") for r in records}))
    c3.metric("Extraction mode", "AI-assisted" if "Hugging Face" in st.session_state.get("planner_status", "") else "Deterministic")
    st.caption(st.session_state.get("planner_status", ""))
    df = pd.DataFrame(records)
    st.dataframe(df, use_container_width=True, hide_index=True)
    a, b = st.columns(2)
    a.download_button("Download CSV", df.to_csv(index=False).encode("utf-8-sig"), "webscout_results.csv", "text/csv", use_container_width=True)
    b.download_button("Download JSON", json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8"), "webscout_results.json", "application/json", use_container_width=True)
    with st.expander("Crawler logs"):
        st.code("\n".join(st.session_state.get("logs", [])) or "No log entries")
elif "records" in st.session_state:
    st.info("The run completed but no pages were collected. Check the URL, network response and crawler logs.")
    logs = st.session_state.get("logs", [])
    if any("HTTP 403" in entry for entry in logs):
        st.warning(
            "The target website refused WebScout's request (HTTP 403). "
            "This is a restriction imposed by the website, not a Streamlit deployment failure. "
            "WebScout does not bypass access controls. Try an official public API or another "
            "publicly accessible source."
        )
    with st.expander("Crawler logs"):
        st.code("\n".join(st.session_state.get("logs", [])))

st.divider()
st.caption("WebScout AI · Public-web collection only · Respect site terms, robots directives and rate limits. Do not use for confidential or regulated data.")
