from pathlib import Path
from unittest.mock import patch
from io import BytesIO
import json

from streamlit.testing.v1 import AppTest
from PIL import Image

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


def test_live_mock_response_renders_partial_and_preserves_original(monkeypatch):
    sample = json.loads((APP.parent / "sample_case" / "synthetic_case.json").read_text(encoding="utf-8"))["report"]
    sample["sections"][5]["findings"][1]["reference_ids"] = ["M04-F99"]
    output = BytesIO()
    Image.new("RGB", (8, 8), "white").save(output, format="PNG")
    png = output.getvalue()
    monkeypatch.setenv("GEMINI_API_KEY", "local-mock-key")
    with patch("urbanlens.gemini.analyze", return_value=sample) as mocked:
        app = AppTest.from_file(APP, default_timeout=10).run()
        app.radio[0].set_value("Live").run()
        app.text_input[0].set_value("Mock site")
        app.file_uploader(key="sat").upload("sat.png", png)
        app.file_uploader(key="map").upload("map.png", png)
        app.file_uploader[3].upload("street.png", png)
        app.checkbox[0].check().run()
        next(button for button in app.button if button.label == "Analyze").click().run()
    assert not app.exception
    assert mocked.call_count == 1
    assert app.session_state.raw_model_response["sections"][5]["findings"][1]["reference_ids"] == ["M04-F99"]
    assert any("Partial analysis" in warning.value for warning in app.warning)
    assert any("M06-F02" in caption.value for caption in app.caption)
    assert len(app.get("download_button")) == 2
