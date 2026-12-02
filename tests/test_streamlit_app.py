from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_streamlit_workspace_renders_without_runtime_exceptions():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(str(app_path), default_timeout=20).run()

    assert not app.exception
    assert any(button.label == "Start collection" for button in app.button)
    assert any("WebScout AI" in item.value for item in app.markdown)



def test_streamlit_workspace_surfaces_partial_extraction_warnings():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(str(app_path), default_timeout=20).run()
    app.session_state["records"] = [
        {
            "source_url": "https://example.org/large-report.pdf",
            "document_type": "pdf",
            "title": "Large report",
            "completeness_status": "partial",
            "is_truncated": True,
            "extraction_warnings": ["Only 2 of 3 PDF pages were processed."],
        }
    ]
    app.run()

    assert not app.exception
    assert any("partial results or extraction warnings" in item.value for item in app.warning)
    assert any("Only 2 of 3 PDF pages were processed." in item.value for item in list(app.markdown) + list(app.text))
