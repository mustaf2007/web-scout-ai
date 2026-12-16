from __future__ import annotations
import importlib.util
import json
import os
import shutil
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import pandas as pd
import streamlit as st
from webscout.crawler import Crawler
from webscout.browser import browser_egress_isolation_enabled
from webscout.documents import get_available_ocr_languages
from webscout.models import CrawlConfig
from webscout.schema import parse_record_schema, parse_json_field_mapping
from webscout.exports import records_to_csv, records_to_tsv
from webscout.quality import summarize_collection_quality
from webscout.research_quality import analyze_research_records, build_coverage_report, extract_requested_year_window
from webscout.planner import build_plan
from webscout.research import build_evidence_summary, prepare_review_dataset
from webscout.ui_theme import THEME_NAMES, build_theme_css
from webscout.records import extract_html_records, extract_pdf_table_records, extract_office_table_records, extract_json_records, extract_xml_records, extract_narrative_records
from webscout.opportunities import extract_single_page_opportunity
from webscout.json_normalizer import (
    collect_statistical_observations,
    count_unique_extracted_records,
    json_dumps_preserving_numbers,
    normalize_json_payload,
    observations_to_csv,
    observations_to_json,
)

st.set_page_config(page_title="WebScout AI", page_icon="🕸️", layout="wide")

# The selected theme is session-persistent and changes the complete application shell.
with st.sidebar:
    st.markdown("### Appearance")
    theme_choice = st.selectbox(
        "Color theme",
        options=THEME_NAMES,
        index=0,
        help="Switch the application between Light, Dark, Ocean Blue and Emerald palettes.",
    )
    st.caption("Your theme selection applies across the workspace.")

st.markdown(build_theme_css(theme_choice), unsafe_allow_html=True)
st.markdown("""
<div class="ws-hero">
  <div class="ws-brand-row">
    <div class="ws-mark">W</div>
    <div><p class="ws-eyebrow">Universal Web Intelligence</p><p style="font-size:.78rem;font-weight:700;margin:0;color:var(--ws-muted)">RESEARCH · EXTRACTION · EVIDENCE</p></div>
  </div>
  <h1>WebScout AI</h1>
  <p>Turn public websites and documents into structured, traceable research data. Collect, inspect and export evidence through one focused workspace.</p>
  <div class="ws-hero-meta">
    <span class="ws-chip">● Public-web collection</span>
    <span class="ws-chip">◎ Multi-format extraction</span>
    <span class="ws-chip">↗ Source traceability</span>
  </div>
</div>
""", unsafe_allow_html=True)

st.markdown('<p class="ws-section-kicker">01 / Research workspace</p>', unsafe_allow_html=True)
st.markdown("### Define what you need to collect")
st.write("Describe your research objective and provide public starting URLs. WebScout will build an extraction plan, collect permitted resources and organize the results for review.")
st.info("Supported formats: HTML · PDF · Markdown (MD) · plain text (TXT) · PNG/JPEG/TIFF images · CSV · Excel (XLSX) · Word (DOCX) · PowerPoint (PPTX) · JSON · XML · RSS / Atom. Start with a public page or a direct public document URL. Results appear after a collection run.")
st.warning("Use trusted public sources and documented APIs only. This hosted deployment validates public URLs before requests, but does not provide network-level egress isolation against every DNS-rebinding scenario. Keep JavaScript rendering off unless the source is trusted.")
with st.sidebar:
    st.subheader("Crawl controls")
    max_pages = st.slider("Maximum pages", 1, 50, 10)
    max_depth = st.slider("Link depth", 0, 3, 1)
    discovery_scope = st.selectbox(
        "Discovery scope",
        options=["Relevant pages only", "Starting URLs only", "All same-host pages"],
        index=0,
        help="Relevant mode prioritizes same-host URL paths matching your research keywords. Starting URLs only disables link and sitemap expansion.",
    )
    delay = st.slider("Delay per page (seconds)", 0.5, 10.0, 1.0, 0.5)
    obey_robots = st.checkbox("Respect robots.txt", value=True, disabled=True)
    st.caption("robots.txt checks are always enabled in this release.")
    st.caption("Public HTTP(S) pages and supported public documents only. Private/local addresses are blocked.")
    st.caption("Document extraction depends on the format, file size, server response and whether the content is machine-readable. Scanned-PDF and raster-image OCR are available as optional experimental modes.")
    browser_available = importlib.util.find_spec("playwright") is not None
    browser_egress_isolated = browser_egress_isolation_enabled()
    render_javascript = st.checkbox(
        "Render JavaScript pages (experimental)",
        value=False,
        disabled=not (browser_available and browser_egress_isolated),
        help="Enabled only when the deployment explicitly attests that Chromium is protected by verified connection-time network egress controls.",
    )
    if not browser_available:
        st.caption("Browser engine unavailable: install the optional Playwright dependency to enable this mode.")
    elif not browser_egress_isolated:
        st.caption("JavaScript rendering is locked. Verify network-level egress isolation for the browser worker before setting WEBSCOUT_BROWSER_EGRESS_ISOLATED=1.")
    else:
        st.caption("Browser mode is opt-in and remains subject to the isolated worker's enforced outbound network policy.")
    ocr_dependencies_available = (
        importlib.util.find_spec("fitz") is not None
        and importlib.util.find_spec("pytesseract") is not None
        and importlib.util.find_spec("PIL") is not None
        and shutil.which("tesseract") is not None
    )
    available_ocr_languages = (
        get_available_ocr_languages() if ocr_dependencies_available else []
    )
    ocr_runtime_available = ocr_dependencies_available and bool(available_ocr_languages)
    ocr_scanned_pdfs = st.checkbox(
        "OCR scanned PDF pages (experimental)",
        value=False,
        disabled=not ocr_runtime_available,
        help="OCR runs only on pages without extractable text. It is limited to five pages per PDF by default.",
    )
    ocr_images = st.checkbox(
        "OCR public PNG, JPEG and TIFF images (experimental)",
        value=False,
        disabled=not ocr_runtime_available,
        help="OCR is opt-in, limited to five image frames and 20 million pixels per frame.",
    )
    default_ocr_languages = (
        ["eng"] if "eng" in available_ocr_languages
        else available_ocr_languages[:1]
    )
    selected_ocr_languages = st.multiselect(
        "OCR languages",
        options=available_ocr_languages,
        default=default_ocr_languages,
        disabled=not (ocr_scanned_pdfs or ocr_images),
        help="Select one or more installed Tesseract languages. Select both eng and ara for mixed English-Arabic pages.",
    )
    ocr_language = "+".join(selected_ocr_languages)
    if not ocr_dependencies_available:
        st.caption("OCR engine unavailable: PyMuPDF, pytesseract, Pillow and the Tesseract executable are required.")
    elif not available_ocr_languages:
        st.warning("Tesseract is installed, but no recognition language data could be detected. Install trained-data packages to enable OCR.")
    elif ocr_scanned_pdfs or ocr_images:
        st.caption(
            "Detected installed OCR languages: "
            + ", ".join(available_ocr_languages)
            + ". Select multiple languages for mixed-language pages."
        )
    ocr_extract_tables = st.checkbox(
        "Recover table candidates from scanned PDFs (experimental)",
        value=False,
        disabled=not (ocr_dependencies_available and ocr_scanned_pdfs),
        help="Uses Tesseract word positions to infer rows and columns. Candidates are review-only and are not added to statistical observations.",
    )

with st.container(border=True):
    goal = st.text_area(
        "Research objective",
        placeholder="Example: Collect the title, publication date, author and summary of public research articles.",
        height=100,
        help="Be specific about the information, indicators or fields you want to collect.",
    )
    st.caption("The objective guides deterministic keyword matching and extraction planning. The evidence summary is generated from collected counts; it does not automatically produce AI-authored analysis or enforce arbitrary instructions in this text.")
    urls_text = st.text_area(
        "Starting URLs · one per line",
        placeholder="https://example.org/research",
        height=110,
        help="Use public HTTP or HTTPS pages, feeds, APIs or direct document links.",
    )
    with st.expander("Advanced extraction settings"):
        selected_fields = st.multiselect("HTML fields", ["title", "description", "headings", "text", "links", "tables", "canonical", "meta"], default=["title", "description", "headings", "text", "tables"])
        selectors_raw = st.text_area("Optional CSS selectors (JSON)", value="{}")
        st.caption("For documented JSON APIs, map output fields to dotted paths in the source objects. Leave blank to keep records unclassified.")
        json_field_mapping_raw = st.text_area(
            "JSON API field mapping (JSON)",
            value="",
            height=110,
            placeholder='{"indicator":"series.name","geography":"country.name","year":"date","value":"amount","unit":"unit"}',
            help="Allowed outputs include indicator, indicator_code, country, geography, country_code, year, value, unit and source metadata. Mapping does not infer missing fields.",
        )
    with st.expander("Universal record schema", expanded=True):
        st.write("Define fields for repeated items using field_name: alias one, alias two. Leave blank to use built-in fields.")
        schema_text = st.text_area("Custom fields and label aliases", value="", height=100, placeholder="closing_date: deadline, apply by\\nsector: sector, industry\\nannual_value: GDP, gross domestic product")
        min_records = st.number_input("Minimum items in repeated HTML groups", min_value=2, max_value=10, value=2, help="This threshold applies only to repeated cards, tables and JSON-LD arrays. Standalone detail pages can still produce one evidence-backed opportunity record.")
        max_records = st.number_input("Maximum extracted items per page", min_value=1, max_value=500, value=200)

    with st.expander("Research classification and duplicate review"):
        st.caption("Optional, configurable rules. Matching is transparent and non-matching records remain uncertain. Duplicate candidates are flagged for review, never silently deleted.")
        include_terms_raw = st.text_area(
            "Inclusion terms (comma or new line separated)",
            value="",
            height=70,
            placeholder="vacancy, job, position, recruitment",
        )
        exclude_terms_raw = st.text_area(
            "Exclusion terms (comma or new line separated)",
            value="",
            height=70,
            placeholder="scholarship, tender, procurement, training, news",
        )



if st.button("Start collection", type="primary", use_container_width=True):
    urls = [u.strip() for u in urls_text.splitlines() if u.strip()]
    if (ocr_scanned_pdfs or ocr_images) and not ocr_language:
        st.error("Select at least one installed OCR language.")
    elif not urls:
        st.error("Enter at least one URL.")
    elif len(urls) > 10:
        st.error("For this release, provide no more than 10 starting URLs per run.")
    else:
        try:
            selectors = json.loads(selectors_raw or "{}")
            record_schema = parse_record_schema(schema_text)
            json_field_mapping = parse_json_field_mapping(json_field_mapping_raw)
            if not isinstance(selectors, dict) or len(selectors) > 20 or not all(isinstance(k, str) and isinstance(v, str) and len(k) <= 60 and len(v) <= 250 for k, v in selectors.items()):
                raise ValueError("CSS selectors must be a JSON object with at most 20 short field names and selectors.")
            if "HF_TOKEN" in st.secrets and st.secrets["HF_TOKEN"]:
                os.environ["HF_TOKEN"] = str(st.secrets["HF_TOKEN"])
            if "HF_MODEL" in st.secrets and st.secrets["HF_MODEL"]:
                os.environ["HF_MODEL"] = str(st.secrets["HF_MODEL"])
            with st.spinner("Preparing extraction plan and collecting public pages and documents…"):
                plan, planner_status = build_plan(goal or "Extract useful page information")
                if selected_fields:
                    plan.fields = selected_fields
                if selectors:
                    plan.css_selectors = selectors
                discovery_mode = {"Relevant pages only": "relevant", "Starting URLs only": "seed_only", "All same-host pages": "broad"}[discovery_scope]
                config = CrawlConfig(max_pages=max_pages, max_depth=max_depth, delay_seconds=delay, obey_robots=True, max_response_bytes=5_000_000, discovery_mode=discovery_mode)
                crawler = Crawler(config)
                records = crawler.run(
                    urls,
                    plan,
                    render_javascript=render_javascript,
                    ocr_scanned_pdfs=ocr_scanned_pdfs,
                    ocr_max_pages=5,
                    ocr_language=ocr_language,
                    ocr_extract_tables=ocr_extract_tables,
                    ocr_images=ocr_images,
                    ocr_image_max_pages=5,
                )
            st.session_state["records"] = records
            st.session_state["logs"] = crawler.logs
            st.session_state["planner_status"] = planner_status
            st.session_state["plan"] = plan.model_dump()
            st.session_state["record_schema"] = record_schema
            st.session_state["json_field_mapping"] = json_field_mapping
            st.session_state["min_repeated_records"] = int(min_records)
            st.session_state["max_repeated_records"] = int(max_records)
        except Exception as exc:
            st.error(f"Could not start collection: {exc}")

records = st.session_state.get("records", [])
if records:
    st.divider()
    st.markdown('<p class="ws-section-kicker">02 / Evidence and outputs</p>', unsafe_allow_html=True)
    st.subheader("Collection results")
    json_records = [record for record in records if record.get("document_type") == "json"]
    json_normalizations = [
        (record, normalize_json_payload(
            record.get("_json_raw_text") or record.get("json_data"),
            record.get("source_url", ""),
            field_mapping=st.session_state.get("json_field_mapping", {}),
            retrieval_metadata=record.get("provenance", {}),
        ))
        for record in json_records
    ]
    observations = collect_statistical_observations(records, json_normalizations)

    def api_endpoint_key(source_url: str) -> str:
        parts = urlsplit(source_url)
        query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key.lower() != "page"]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))

    api_page_coverage = {}
    for source_record, normalized_result in json_normalizations:
        endpoint_key = api_endpoint_key(source_record.get("source_url", ""))
        page = normalized_result.get("pagination", {}).get("page") or 1
        pages = normalized_result.get("pagination", {}).get("pages")
        coverage = api_page_coverage.setdefault(endpoint_key, {"collected": set(), "pages": pages})
        coverage["collected"].add(page)
        if pages is not None:
            coverage["pages"] = max(int(coverage["pages"] or 0), int(pages))
    html_page_records = [record for record in records if record.get("document_type") == "html"]
    schema_for_run = st.session_state.get("record_schema", {})
    generic_records = []
    single_page_source_urls = set()
    for page in html_page_records:
        html_source = page.get("_rendered_html") or page.get("_source_html") or ""
        generic_records.extend(extract_html_records(
            html_source,
            page.get("source_url", ""),
            schema=schema_for_run,
            min_records=st.session_state.get("min_repeated_records", 2),
            max_records=st.session_state.get("max_repeated_records", 200),
        ))
        # A detail page may represent one complete opportunity without any
        # repeated cards. Extract it independently of the repeated-item threshold.
        single_page_record = extract_single_page_opportunity(page, schema=schema_for_run)
        if single_page_record:
            # Keep one canonical page-level candidate and avoid a second,
            # fragmentary narrative candidate from the same HTML page.
            page_url = single_page_record["source_url"]
            single_page_source_urls.add(page_url)
            generic_records = [
                existing for existing in generic_records
                if not (
                    existing.get("source_url") == page_url
                    and str(existing.get("job_title") or existing.get("title") or "").casefold()
                    == str(single_page_record.get("job_title") or "").casefold()
                )
            ]
            generic_records.append(single_page_record)
    # Deterministic narrative extraction: only explicit labelled values are promoted.
    narrative_documents = [
        record for record in records
        if record.get("document_type") in {"html", "pdf", "docx", "pptx", "txt", "markdown"}
        and not (
            record.get("document_type") == "html"
            and record.get("source_url") in single_page_source_urls
        )
    ]
    for document in narrative_documents:
        if len(generic_records) >= 2000:
            break
        doc_type = document.get("document_type", "")
        segments = []
        if doc_type == "html":
            segments = document.get("narrative_segments", [])
        elif doc_type in {"txt", "markdown"}:
            segments = document.get("narrative_segments", [])
        if doc_type == "pdf":
            segments = [
                {"text": page.get("text", ""), "source_page": page.get("page")}
                for page in document.get("pdf_page_extraction", [])
                if page.get("text", "").strip()
            ]
        elif doc_type == "docx":
            segments = [
                {"text": paragraph, "source_paragraph": index}
                for index, paragraph in enumerate(document.get("paragraphs", []), start=1)
            ]
        elif doc_type == "pptx":
            for slide in document.get("slides", []):
                for element in slide.get("elements", []):
                    if isinstance(element, str) and element.strip():
                        segments.append({
                            "text": element,
                            "source_slide": slide.get("slide"),
                        })
        if segments:
            generic_records.extend(extract_narrative_records(
                segments,
                document.get("source_url", ""),
                schema=schema_for_run,
                document_type=doc_type,
                max_records=2000 - len(generic_records),
            ))
    pdf_document_records = [record for record in records if record.get("document_type") == "pdf"]
    for document in pdf_document_records:
        if len(generic_records) >= 2000:
            break
        generic_records.extend(extract_pdf_table_records(
            document.get("pdf_tables", []),
            document.get("source_url", ""),
            schema=schema_for_run,
            document_title=document.get("title", ""),
            max_records=2000 - len(generic_records),
        ))
    tabular_documents = [record for record in records if record.get("document_type") in {"csv", "xlsx", "docx", "pptx"}]
    for document in tabular_documents:
        if len(generic_records) >= 2000:
            break
        document_type = document.get("document_type", "")
        tables = []
        if document_type == "csv":
            tables = [{"rows": document.get("tables", [[]])[0], "title": "CSV data"}]
        elif document_type == "xlsx":
            tables = [{"rows": sheet.get("rows", []), "sheet_name": sheet.get("title", "")}
                      for sheet in document.get("sheets", [])]
        elif document_type == "docx":
            tables = [{"rows": table, "title": f"Word table {index + 1}"}
                      for index, table in enumerate(document.get("tables", []))]
        elif document_type == "pptx":
            for slide in document.get("slides", []):
                for element in slide.get("elements", []):
                    if isinstance(element, dict) and isinstance(element.get("table"), list):
                        tables.append({"rows": element["table"], "slide_number": slide.get("slide")})
        generic_records.extend(extract_office_table_records(
            tables,
            document.get("source_url", ""),
            schema=schema_for_run,
            document_title=document.get("title", ""),
            document_type=document_type,
            max_records=2000 - len(generic_records),
        ))
    structured_documents = [record for record in records if record.get("document_type") in {"json", "xml"}]
    for document in structured_documents:
        if len(generic_records) >= 2000:
            break
        document_type = document.get("document_type", "")
        remaining = 2000 - len(generic_records)
        if document_type == "json":
            extracted = extract_json_records(
                document.get("json_data"),
                document.get("source_url", ""),
                schema=schema_for_run,
                max_records=remaining,
            )
        else:
            extracted = extract_xml_records(
                document.get("text", ""),
                document.get("source_url", ""),
                schema=schema_for_run,
                max_records=remaining,
            )
        generic_records.extend(extracted)
    generic_records_limit_reached = len(generic_records) >= 2000
    generic_records = generic_records[:2000]
    include_terms = [term.strip() for term in include_terms_raw.replace("\n", ",").split(",") if term.strip()]
    exclude_terms = [term.strip() for term in exclude_terms_raw.replace("\n", ",").split(",") if term.strip()]
    requested_year_window = extract_requested_year_window(goal or "")
    requested_years = (
        range(int(requested_year_window[0][:4]), int(requested_year_window[1][:4]) + 1)
        if requested_year_window else ()
    )
    research_analysis = analyze_research_records(
        generic_records,
        include_terms=include_terms,
        exclude_terms=exclude_terms,
        years=requested_years,
    )
    generic_records = research_analysis["records"]
    pdf_records = [record for record in records if record.get("document_type") == "pdf"]
    image_records = [record for record in records if record.get("document_type") == "image"]
    ocr_table_candidates = [
        table for record in pdf_records
        for table in record.get("pdf_ocr_table_candidates", [])
    ]
    feed_records = [record for record in records if record.get("document_type") == "feed"]
    json_records = [record for record in records if record.get("document_type") == "json"]
    csv_records = [record for record in records if record.get("document_type") == "csv"]
    spreadsheet_records = [record for record in records if record.get("document_type") == "xlsx"]
    word_records = [record for record in records if record.get("document_type") == "docx"]
    presentation_records = [record for record in records if record.get("document_type") == "pptx"]
    xml_records = [record for record in records if record.get("document_type") == "xml"]
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Pages / documents", len(records))
    c2.metric("Unique source URLs", len({r.get("source_url") for r in records}))
    c3.metric("PDF documents", len(pdf_records))
    c4.metric("RSS / Atom feeds", len(feed_records))
    c5.metric("JSON API responses", len(json_records))
    c6.metric("Candidate observations", len(observations))
    partial_sources = [
        item for item in records
        if item.get("completeness_status") == "partial"
        or item.get("is_truncated") is True
        or item.get("extraction_warnings")
    ]
    partial_source_urls = {item.get("source_url") for item in partial_sources}
    normalization_warning_count = 0
    for source_record, normalized_result in json_normalizations:
        normalization_warning_count += len(normalized_result.get("extraction_warnings", []))
        if (
            normalized_result.get("completeness_status") in {"partial", "failed"}
            and source_record.get("source_url") not in partial_source_urls
        ):
            partial_sources.append({
                **source_record,
                "completeness_status": normalized_result.get("completeness_status"),
                "is_truncated": normalized_result.get("is_truncated", False),
                "extraction_warnings": normalized_result.get("extraction_warnings", []),
            })
            partial_source_urls.add(source_record.get("source_url"))
    extraction_warning_count = (
        sum(len(item.get("extraction_warnings", [])) for item in records)
        + normalization_warning_count
    )
    status_col1, status_col2 = st.columns(2)
    status_col1.metric("Partial / warning sources", len(partial_sources))
    status_col2.metric("Extraction warnings", extraction_warning_count)
    quality_summary = summarize_collection_quality(records)
    quality_col1, quality_col2, quality_col3 = st.columns(3)
    quality_col1.metric("Automated quality passed", quality_summary["quality_status_counts"].get("passed", 0))
    quality_col2.metric("Needs review", quality_summary["quality_status_counts"].get("needs_review", 0))
    quality_col3.metric("Missing source URLs", quality_summary["records_missing_source_url"])
    st.caption("Automated quality checks are screening signals, not human approval or proof of factual correctness.")
    source_coverage = build_coverage_report(records, years=requested_years)
    st.markdown("#### Source-page date coverage")
    st.caption("These counts describe pages and documents actually collected, not every URL discovered in a sitemap or the source's complete archive.")
    source_years = set(source_coverage["observed_publication_year_counts"])
    source_years.update(source_coverage["records_by_publication_year"])
    source_years.update(source_coverage["observed_url_date_evidence_year_counts"])
    if source_years:
        st.dataframe(
            pd.DataFrame([
                {
                    "Year": year,
                    "Publication metadata records": source_coverage["observed_publication_year_counts"].get(year, 0),
                    "URL date-path evidence (unverified)": source_coverage["observed_url_date_evidence_year_counts"].get(year, 0),
                }
                for year in sorted(source_years)
            ]),
            use_container_width=True,
            hide_index=True,
        )
    source_cov_col1, source_cov_col2, source_cov_col3 = st.columns(3)
    source_cov_col1.metric("Collected source pages / documents", source_coverage["record_count"])
    source_cov_col2.metric("Unknown publication dates", source_coverage["records_with_unknown_publication_date"])
    source_cov_col3.metric("No full date in URL path", source_coverage["records_with_unknown_url_date_evidence"])
    if partial_sources:
        st.warning(
            f"{len(partial_sources)} source(s) returned partial results or extraction warnings. "
            "Review the source-specific completeness details before relying on coverage."
        )
        with st.expander("Review extraction completeness and warnings"):
            for source_index, source_record in enumerate(partial_sources, start=1):
                st.markdown(
                    f"**{source_index}. {source_record.get('title') or source_record.get('document_type', 'Source')}**"
                )
                st.caption(
                    f"{source_record.get('source_url', '')} · "
                    f"Status: {source_record.get('completeness_status', 'warning')} · "
                    f"Truncated: {'Yes' if source_record.get('is_truncated') else 'Not reported'}"
                )
                for warning in source_record.get("extraction_warnings", []):
                    st.write(f"- {warning}")
    if ocr_table_candidates:
        st.caption(f"Scanned-PDF OCR table candidates requiring review: {len(ocr_table_candidates)}")
    f1, f2, f3, f4, f5, f6 = st.columns(6)
    f1.metric("CSV datasets", len(csv_records))
    f2.metric("Excel workbooks", len(spreadsheet_records))
    f3.metric("Word documents", len(word_records))
    f4.metric("Presentations", len(presentation_records))
    f5.metric("XML documents", len(xml_records))
    f6.metric("Images", len(image_records))
    statuses = pd.Series([item.get("quality_status", "incomplete") for item in observations]).value_counts().to_dict()
    q1, q2, q3 = st.columns(3)
    q1.metric("Validated", statuses.get("validated", 0))
    q2.metric("Needs review", statuses.get("needs_review", 0))
    q3.metric("Incomplete", statuses.get("incomplete", 0))
    missing_observation_values = sum(item.get("source_value", item.get("value")) is None for item in observations)
    duplicate_observations = sum(
        any("Duplicate country-indicator-year" in warning for warning in item.get("quality_warnings", []))
        for item in observations
    )
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total extracted records", count_unique_extracted_records(generic_records, observations))
    m2.metric("Universal records", len(generic_records))
    m3.metric("Missing observation values", missing_observation_values)
    m4.metric("Duplicate observations", duplicate_observations)
    st.caption("Total extracted records counts unique source-row IDs across Universal Records and Statistical Observations; document/page counts are shown separately above. Candidate observations are not automatically research-ready.")
    c5, c6 = st.columns(2)
    c5.metric("Extraction mode", "AI-assisted planning" if "Hugging Face" in st.session_state.get("planner_status", "") else "Deterministic")
    c6.metric("Source traceability", "Enabled")
    st.caption(st.session_state.get("planner_status", ""))
    if generic_records_limit_reached:
        st.warning(
            "The 2,000-item Universal Records processing limit was reached. "
            "Additional candidate records may have been omitted; inspect the source documents and original exports."
        )
    logs = st.session_state.get("logs", [])
    if any("Access Restricted" in entry or "HTTP 403" in entry for entry in logs):
        st.warning("One or more resources refused access. WebScout records the restriction and does not bypass authentication, anti-bot controls or other access protections.")
    if any("Not Acceptable" in entry or "HTTP 406" in entry for entry in logs):
        st.warning("Some resources returned HTTP 406. Use a documented public format, official download or API where available.")
    if any("Rate Limited" in entry or "HTTP 429" in entry for entry in logs):
        st.warning("A source rate-limited this run. WebScout stopped requesting that resource; respect the site's rate limits.")
    tabs = st.tabs(["Collected pages & documents", "Universal records", "Statistical observations", "PDF documents", "Spreadsheets & Office", "CSV datasets", "XML documents", "RSS / Atom feeds", "JSON APIs", "Crawler logs", "Images & OCR"])
    with tabs[0]:
        df = pd.DataFrame(records).drop(columns=["_source_html", "_rendered_html", "_json_raw_text"], errors="ignore")
        st.dataframe(df, use_container_width=True, hide_index=True)
        a, b = st.columns(2)
        a.download_button("Download all records (CSV)", records_to_csv([{key: value for key, value in row.items() if key not in {"_source_html", "_rendered_html", "_json_raw_text"}} for row in records]).encode("utf-8-sig"), "webscout_results.csv", "text/csv", use_container_width=True)
        b.download_button("Download all records (JSON)", json_dumps_preserving_numbers(records, ensure_ascii=False, indent=2).encode("utf-8"), "webscout_results.json", "application/json", use_container_width=True)
    with tabs[1]:
        st.markdown("#### Generic repeated records")
        st.caption("Separate from statistical observations. Supports repeated HTML cards/lists, HTML tables, JSON-LD arrays, PDF text-layer tables, CSV/Excel/Office tables, repeated JSON/XML structures, and explicitly labelled narrative fields in PDF, Word and PowerPoint text. Narrative candidates require human review; unstated values are never inferred.")
        if generic_records:
            generic_df = pd.DataFrame(generic_records)
            st.metric("Repeated items extracted", len(generic_df))
            coverage = research_analysis["coverage"]
            coverage_col1, coverage_col2, coverage_col3, coverage_col4 = st.columns(4)
            coverage_col1.metric("Records with publication metadata", coverage["record_count"] - coverage["records_with_unknown_publication_date"])
            coverage_col2.metric("Unknown publication dates", coverage["records_with_unknown_publication_date"])
            coverage_col3.metric("URL date-path evidence", sum(coverage["url_date_evidence_by_year"].values()))
            coverage_col4.metric("Duplicate candidates", len(research_analysis["duplicate_candidates"]))
            st.caption(coverage["scope_note"])
            if coverage["records_by_publication_year"] or coverage["url_date_evidence_by_year"]:
                coverage_years = set(coverage["records_by_publication_year"])
                coverage_years.update(coverage["url_date_evidence_by_year"])
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Year": year,
                            "Publication metadata records": coverage["records_by_publication_year"].get(year, 0),
                            "URL date-path evidence (unverified)": coverage["url_date_evidence_by_year"].get(year, 0),
                        }
                        for year in sorted(coverage_years)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            classification_counts = coverage["classification_counts"]
            if research_analysis["classification_configured"]:
                st.caption("Classification results: " + " · ".join(
                    f"{status}: {count}" for status, count in classification_counts.items()
                ))
            else:
                st.caption("Classification not configured. Records are retained without relevance labels.")
            if research_analysis["duplicate_candidates"]:
                with st.expander("Review duplicate candidates"):
                    st.dataframe(pd.DataFrame(research_analysis["duplicate_candidates"]), use_container_width=True, hide_index=True)
                    st.caption("Duplicate candidates remain in the dataset and exports until a reviewer decides whether they represent the same item.")
            st.dataframe(generic_df, use_container_width=True, hide_index=True)
            st.download_button("Download universal records (CSV)", records_to_csv(generic_records).encode("utf-8-sig"), "webscout_universal_records.csv", "text/csv", use_container_width=True)
            st.download_button("Download universal records (TSV)", records_to_tsv(generic_records).encode("utf-8"), "webscout_universal_records.tsv", "text/tab-separated-values", use_container_width=True)
            st.download_button("Download universal records (JSON)", json_dumps_preserving_numbers(generic_records, ensure_ascii=False, indent=2).encode("utf-8"), "webscout_universal_records.json", "application/json", use_container_width=True)
        else:
            st.info("No supported universal records or repeated HTML structures, HTML tables, JSON-LD arrays or tabular document structures were detected. This does not mean the source contains no useful information.")

    with tabs[2]:
        if observations:
            st.markdown("#### Observation review")
            st.caption("Review decisions and corrections are session-only. Original extracted fields remain read-only; edit reviewed_* fields to preserve a before/after comparison.")
            review_df = pd.DataFrame(prepare_review_dataset(observations))
            editable_columns = {
                "reviewed_indicator", "reviewed_year", "reviewed_value",
                "reviewed_unit", "reviewed_geography", "review_decision", "reviewer_note",
            }
            edited_review = st.data_editor(
                review_df,
                use_container_width=True,
                hide_index=True,
                key="webscout_observation_review",
                disabled=[column for column in review_df.columns if column not in editable_columns],
                column_config={
                    "reviewed_indicator": st.column_config.TextColumn("Corrected indicator", max_chars=300),
                    "reviewed_unit": st.column_config.TextColumn("Corrected unit", max_chars=100),
                    "reviewed_geography": st.column_config.TextColumn("Corrected geography", max_chars=120),
                    "reviewer_note": st.column_config.TextColumn("Reviewer note", max_chars=500),
                    "review_decision": st.column_config.SelectboxColumn(
                        "Review decision",
                        options=["unreviewed", "approved", "rejected"],
                        required=True,
                    ),
                },
            )
            reviewed_records = edited_review.to_dict(orient="records")
            approved_df = edited_review[edited_review["review_decision"] == "approved"].copy()
            st.caption(
                f"Review decisions: {int((edited_review['review_decision'] == 'approved').sum())} approved · "
                f"{int((edited_review['review_decision'] == 'rejected').sum())} rejected · "
                f"{int((edited_review['review_decision'] == 'unreviewed').sum())} unreviewed"
            )
            if not approved_df.empty:
                st.warning("Manual approval is a reviewer decision, not a change to the machine-generated quality_status. Retain the original warnings when using these observations.")
            status_filter = st.multiselect(
                "Quality status filter",
                sorted(edited_review["quality_status"].dropna().unique()),
                default=sorted(edited_review["quality_status"].dropna().unique()),
            )
            filtered_review = edited_review[edited_review["quality_status"].isin(status_filter)]
            a, b, c = st.columns(3)
            a.download_button(
                "Download all candidates (CSV)",
                filtered_review.to_csv(index=False).encode("utf-8-sig"),
                "webscout_statistical_observations.csv",
                "text/csv",
                use_container_width=True,
            )
            b.download_button(
                "Download reviewed observations (JSON)",
                json_dumps_preserving_numbers(reviewed_records, ensure_ascii=False, indent=2).encode("utf-8"),
                "webscout_reviewed_observations.json",
                "application/json",
                use_container_width=True,
            )
            c.download_button(
                "Download manually approved (CSV)",
                approved_df.to_csv(index=False).encode("utf-8-sig"),
                "webscout_approved_observations.csv",
                "text/csv",
                use_container_width=True,
                disabled=approved_df.empty,
            )
            st.markdown("#### Evidence summary")
            brief = build_evidence_summary(records, observations)
            summary_sections = brief["sections"]
            st.markdown("**Executive summary**")
            st.write(summary_sections["executive_summary"])
            st.markdown("**Key findings**")
            for finding in summary_sections["key_findings"]:
                st.write(f"• {finding}")
            st.markdown("**Source description**")
            st.write(summary_sections["source_description"])
            validation = brief["validation"]
            st.caption(
                f"Word-limit validation: {'PASS' if validation['compliant'] else 'FAIL'} · "
                f"{validation['total_words']}/{validation['total_limit']} narrative words. "
                "Limits: 100-word summary, 25 words per finding, 30-word source description, 200 words total."
            )
            st.download_button(
                "Download evidence summary (JSON)",
                json_dumps_preserving_numbers(brief, ensure_ascii=False, indent=2).encode("utf-8"),
                "webscout_evidence_summary.json",
                "application/json",
            )
        else:
            st.info("No year-aligned numeric observations were detected. Tables without explicit year headers are retained as source tables but are not converted into time-series observations.")
    with tabs[3]:
        if pdf_records:
            pdf_summary = [{key: record.get(key) for key in ["title", "source_url", "page_count", "pdf_pages_with_text", "pdf_ocr_page_count", "pdf_ocr_status"]} for record in pdf_records]
            st.dataframe(pd.DataFrame(pdf_summary), use_container_width=True, hide_index=True)
            for index, record in enumerate(pdf_records, start=1):
                with st.expander(f"PDF {index}: {record.get('title') or record.get('source_url')}"):
                    st.write(f"Source: {record.get('source_url')}")
                    st.write(f"Pages processed: {record.get('pages_processed', record.get('page_count', 0))} / {record.get('page_count', 0)}")
                    st.write(f"OCR status: {record.get('pdf_ocr_status', 'disabled')}")
                    if record.get("pdf_ocr_pages"):
                        st.write(f"OCR pages: {', '.join(map(str, record['pdf_ocr_pages']))}")
                    for warning in record.get("pdf_ocr_warnings", []):
                        st.warning(warning)
                    candidates = record.get("pdf_ocr_table_candidates", [])
                    if candidates:
                        st.markdown("**OCR table candidates — review required**")
                        for table_index, candidate in enumerate(candidates, start=1):
                            st.caption(
                                f"Page {candidate.get('page')} · {candidate.get('row_count')} rows · "
                                f"{candidate.get('column_count')} columns · mean OCR confidence "
                                f"{candidate.get('mean_confidence')}%"
                            )
                            st.dataframe(
                                pd.DataFrame(candidate.get("rows", [])),
                                use_container_width=True,
                                hide_index=True,
                            )
                            for candidate_warning in candidate.get("warnings", []):
                                st.warning(candidate_warning)
                        st.download_button(
                            "Download OCR table candidates (JSON)",
                            json_dumps_preserving_numbers(candidates, ensure_ascii=False, indent=2).encode("utf-8"),
                            f"pdf_{index}_ocr_table_candidates.json",
                            "application/json",
                            use_container_width=True,
                        )
                    st.text(record.get("text", "")[:12000] or "No extractable text; this may be a scanned/image-only PDF.")
        else:
            st.info("No PDF documents were collected in this run.")
    with tabs[4]:
        office_count = len(spreadsheet_records) + len(word_records) + len(presentation_records)
        if office_count:
            for index, record in enumerate(spreadsheet_records, start=1):
                with st.expander(f"Excel {index}: {record.get('title') or record.get('source_url')}"):
                    st.caption(f"Source: {record.get('source_url')} · Sheets: {record.get('sheet_count', 0)}")
                    for sheet in record.get("sheets", []):
                        st.markdown(f"**{sheet.get('title', 'Worksheet')}**")
                        st.dataframe(pd.DataFrame(sheet.get("rows", [])), use_container_width=True, hide_index=True)
            for index, record in enumerate(word_records, start=1):
                with st.expander(f"Word {index}: {record.get('title') or record.get('source_url')}"):
                    st.caption(f"Source: {record.get('source_url')}")
                    st.text(record.get("text", "") or "No paragraph text was extracted.")
                    for table_index, table in enumerate(record.get("tables", []), start=1):
                        st.markdown(f"**Table {table_index}**")
                        st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)
            for index, record in enumerate(presentation_records, start=1):
                with st.expander(f"PowerPoint {index}: {record.get('title') or record.get('source_url')}"):
                    st.caption(f"Source: {record.get('source_url')} · Slides: {record.get('slide_count', 0)}")
                    for slide in record.get("slides", []):
                        st.markdown(f"**Slide {slide.get('slide')}**")
                        for element in slide.get("elements", []):
                            if isinstance(element, str):
                                st.write(element)
                            else:
                                st.dataframe(pd.DataFrame(element.get("table", [])), use_container_width=True, hide_index=True)
        else:
            st.info("No Excel, Word or PowerPoint documents were collected in this run.")
    with tabs[5]:
        if csv_records:
            for index, record in enumerate(csv_records, start=1):
                with st.expander(f"CSV {index}: {record.get('title') or record.get('source_url')}", expanded=index == 1):
                    st.caption(f"Source: {record.get('source_url')} · Rows: {record.get('row_count', 0)} · Columns: {record.get('column_count', 0)}")
                    table = (record.get("tables") or [[]])[0]
                    st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)
        else:
            st.info("No CSV datasets were collected in this run.")
    with tabs[6]:
        if xml_records:
            st.dataframe(pd.DataFrame([
                {
                    "Root element": record.get("xml_root", ""),
                    "Elements": record.get("element_count", 0),
                    "Source URL": record.get("source_url", ""),
                    "Extraction engine": record.get("extraction_method", ""),
                }
                for record in xml_records
            ]), use_container_width=True, hide_index=True)
            for index, record in enumerate(xml_records, start=1):
                with st.expander(f"XML {index}: {record.get('title') or record.get('source_url')}"):
                    st.caption(f"Source: {record.get('source_url')}")
                    st.caption(
                        f"Root: {record.get('xml_root', 'Unknown')} · "
                        f"Elements: {record.get('element_count', 0)} · "
                        f"Engine: {record.get('extraction_method', 'Unknown')}"
                    )
                    st.text(record.get("text", "") or "No text content was extracted.")
        else:
            st.info("No generic XML documents were collected in this run.")
    with tabs[7]:
        if feed_records:
            feed_summary = [
                {"Feed title": record.get("title", ""), "Source URL": record.get("source_url", ""), "Entries": record.get("entry_count", 0)}
                for record in feed_records
            ]
            st.dataframe(pd.DataFrame(feed_summary), use_container_width=True, hide_index=True)
            for index, record in enumerate(feed_records, start=1):
                with st.expander(f"Feed {index}: {record.get('title') or record.get('source_url')}"):
                    st.dataframe(pd.DataFrame(record.get("feed_entries", [])), use_container_width=True, hide_index=True)
        else:
            st.info("No publicly advertised RSS or Atom feeds were collected.")
    with tabs[8]:
        if json_records:
            api_summary = [
                {
                    "Source URL": source.get("source_url", ""),
                    "Title": source.get("title", ""),
                    "Raw items": normalized.get("raw_record_count", source.get("item_count", 0)),
                    "Normalization": normalized.get("normalization_method", ""),
                    "Normalized records": len(normalized.get("normalized_records", [])),
                    "Statistical observations": len(normalized.get("statistical_observations", [])),
                    "Missing values": normalized.get("missing_value_count", 0),
                    "Pages collected": (
                        f"{len(api_page_coverage[api_endpoint_key(source.get('source_url', ''))]['collected'])}/"
                        f"{api_page_coverage[api_endpoint_key(source.get('source_url', ''))]['pages']}"
                        if api_page_coverage[api_endpoint_key(source.get('source_url', ''))].get("pages") is not None
                        else "Not reported"
                    ),
                }
                for source, normalized in json_normalizations
            ]
            st.dataframe(pd.DataFrame(api_summary), use_container_width=True, hide_index=True)
            for index, (record, normalized) in enumerate(json_normalizations, start=1):
                with st.expander(f"JSON API {index}: {record.get('title') or record.get('source_url')}", expanded=index == 1):
                    st.markdown("**Normalization status**")
                    st.write(f"{normalized.get('normalization_status')} · Method: {normalized.get('normalization_method')}")
                    metadata = normalized.get("metadata") or {}
                    if metadata:
                        st.markdown("**Detected API metadata**")
                        st.json(metadata)
                    pagination = normalized.get("pagination") or {}
                    if pagination:
                        st.markdown("**Pagination**")
                        st.json(pagination)
                        endpoint_coverage = api_page_coverage.get(api_endpoint_key(record.get("source_url", "")), {})
                        expected_pages = endpoint_coverage.get("pages")
                        collected_pages = endpoint_coverage.get("collected", set())
                        if expected_pages is not None and len(collected_pages) >= int(expected_pages):
                            st.success(f"All {expected_pages} API page(s) reported by the source were collected.")
                        elif pagination.get("has_more") is True:
                            st.warning(
                                f"Pagination remains incomplete: collected {len(collected_pages)} of "
                                f"{expected_pages or 'an unknown number of'} pages. "
                                "Check crawler logs and increase Maximum pages if the collection limit was reached."
                            )
                        elif pagination.get("has_more") is False:
                            st.success("No additional API pages are reported by this response.")
                    for warning in normalized.get("warnings", []):
                        st.warning(warning)
                    st.markdown("**Original JSON response**")
                    st.json(record.get("json_data"))
                    normalized_rows = normalized.get("normalized_records", [])
                    st.markdown(f"**Normalized records ({len(normalized_rows)})**")
                    if normalized_rows:
                        normalized_frame = pd.json_normalize(normalized_rows, sep=".")
                        st.dataframe(normalized_frame, use_container_width=True, hide_index=True)
                        a, b = st.columns(2)
                        a.download_button(
                            "Download normalized records (CSV)",
                            normalized_frame.to_csv(index=False).encode("utf-8-sig"),
                            f"webscout_json_records_{index}.csv",
                            "text/csv",
                            key=f"json_normalized_csv_{index}",
                        )
                        b.download_button(
                            "Download normalized records (JSON)",
                            json_dumps_preserving_numbers(normalized_rows, ensure_ascii=False, indent=2).encode("utf-8"),
                            f"webscout_json_records_{index}.json",
                            "application/json",
                            key=f"json_normalized_json_{index}",
                        )
                    else:
                        st.info("No repeated object collection was normalized. The original JSON remains available above.")
                    observation_rows = normalized.get("statistical_observations", [])
                    st.markdown(f"**Statistical observations ({len(observation_rows)})**")
                    if observation_rows:
                        observation_frame = pd.DataFrame(observation_rows)
                        st.dataframe(observation_frame.drop(columns=["source_evidence"], errors="ignore"), use_container_width=True, hide_index=True)
                        a, b = st.columns(2)
                        a.download_button(
                            "Download observations (CSV)",
                            observations_to_csv(observation_rows).encode("utf-8-sig"),
                            f"webscout_json_observations_{index}.csv",
                            "text/csv",
                            key=f"json_observations_csv_{index}",
                        )
                        b.download_button(
                            "Download observations (JSON)",
                            observations_to_json(observation_rows).encode("utf-8"),
                            f"webscout_json_observations_{index}.json",
                            "application/json",
                            key=f"json_observations_json_{index}",
                        )
                    st.caption(f"Source evidence is retained per normalized record. Missing source values: {normalized.get('missing_value_count', 0)}.")
                    st.caption("In CSV exports, \\N denotes a null value; an empty field preserves a blank source value.")
        else:
            st.info("No public JSON/API responses were collected. You can provide a documented public JSON endpoint as a starting URL.")
    with tabs[9]:
        st.code("\n".join(st.session_state.get("logs", [])) or "No log entries")
elif "records" in st.session_state:
    st.info("The run completed but no pages or documents were collected. Check the URL, network response and crawler logs.")
    logs = st.session_state.get("logs", [])
    if any("HTTP 403" in entry for entry in logs):
        st.warning("The target website refused WebScout's request (HTTP 403). This is a site-side restriction, not a Streamlit deployment failure. WebScout does not bypass access controls.")
    with st.expander("Crawler logs"):
        st.code("\n".join(logs))

st.divider()
st.markdown('<div style="padding:1rem 0;border-top:1px solid var(--ws-border);margin-top:1.5rem;color:var(--ws-muted);font-size:.78rem"><strong style="color:var(--ws-text)">WebScout AI</strong> &nbsp;·&nbsp; Public-web collection only &nbsp;·&nbsp; Respect site terms, robots directives and rate limits. Do not use for confidential or regulated data.</div>', unsafe_allow_html=True)

if records:
    with tabs[10]:
        if image_records:
            for index, record in enumerate(image_records, start=1):
                with st.expander(f"Image {index}: {record.get('title') or record.get('source_url')}", expanded=index == 1):
                    st.caption(
                        f"Source: {record.get('source_url')} · Format: {record.get('image_format')} · "
                        f"Dimensions: {record.get('image_width')} × {record.get('image_height')} · "
                        f"Frames: {record.get('image_frame_count')}"
                    )
                    st.caption(
                        f"OCR: {record.get('image_ocr_status')} · "
                        f"Frames recognized: {', '.join(map(str, record.get('image_ocr_pages', []))) or 'None'}"
                    )
                    for warning in record.get("image_ocr_warnings", []):
                        st.warning(warning)
                    st.text(record.get("text", "") or "No OCR text was extracted. Enable image OCR and select installed languages to recognize text.")
                    st.download_button(
                        "Download image extraction JSON",
                        json_dumps_preserving_numbers(record, ensure_ascii=False, indent=2).encode("utf-8"),
                        f"webscout_image_{index}.json",
                        "application/json",
                        key=f"image_ocr_download_{index}",
                    )
        else:
            st.info("No supported PNG, JPEG or TIFF images were collected in this run.")
