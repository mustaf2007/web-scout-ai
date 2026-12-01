from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_streamlit_workspace_renders_without_runtime_exceptions():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(str(app_path), default_timeout=20).run()

    assert not app.exception
    assert any(button.label == "Start collection" for button in app.button)
    assert any("WebScout AI" in item.value for item in app.markdown)
