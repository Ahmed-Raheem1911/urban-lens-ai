from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_demo_screen_loads_saved_results_and_download_control():
    app = AppTest.from_file(APP, default_timeout=10).run()
    assert not app.exception
    analyze = next(button for button in app.button if button.label == "Analyze")
    analyze.click().run()
    assert not app.exception
    assert any("SAVED SYNTHETIC DEMO RESULT" in warning.value for warning in app.warning)
    download = app.get("download_button")
    assert len(download) == 1
    assert getattr(download[0], "label") == "Download Markdown report"
    assert download[0].proto.url.endswith(".md")


def test_live_missing_inputs_shows_guidance_without_request():
    app = AppTest.from_file(APP, default_timeout=10).run()
    app.radio[0].set_value("Live").run()
    assert any("Upload at least one image" in warning.value for warning in app.warning)
    next(button for button in app.button if button.label == "Analyze").click().run()
    assert any("Upload at least one image" in error.value or "Enter a site name" in error.value
               for error in app.error)


def test_demo_single_module_and_diagnosis_dependency():
    app = AppTest.from_file(APP, default_timeout=10).run()
    app.selectbox[0].set_value("06 Urban Diagnosis").run()
    next(button for button in app.button if button.label == "Analyze").click().run()
    assert any("Run Full Report" in error.value for error in app.error)
    app.selectbox[0].set_value("04 Walkability").run()
    next(button for button in app.button if button.label == "Analyze").click().run()
    assert not app.error
    assert any("SAVED SYNTHETIC DEMO RESULT" in warning.value for warning in app.warning)
    assert len(app.get("download_button")) == 1
    assert [section["module_id"] for section in app.session_state.report["sections"]] == ["04"]


def test_demo_makes_zero_api_calls():
    with patch("urbanlens.gemini.analyze", side_effect=AssertionError("Demo called Gemini")) as mocked:
        app = AppTest.from_file(APP, default_timeout=10).run()
        next(button for button in app.button if button.label == "Analyze").click().run()
    assert not app.exception
    assert mocked.call_count == 0
