import json
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError

import pytest

from urbanlens.core import (MODULES, ReportError, available_modules, build_prompt, load_modules,
                            markdown_report, merge_sections, missing_inputs, validate_report, verify_on_site)
from urbanlens.gemini import GeminiUnavailable, analyze, classify_error
import urbanlens.gemini as gemini


ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "sample_case" / "synthetic_case.json").read_text(encoding="utf-8"))


def test_all_seven_module_files_load():
    modules = load_modules()
    assert list(modules) == list(MODULES)
    assert all(len(text) > 100 for text in modules.values())


def test_partial_inputs_and_reference_url_not_fetched():
    assert missing_inputs({}) == ["satellite image", "street-map image"]
    assert missing_inputs({"STREET-01": {}}) == ["satellite image", "street-map image"]
    assert available_modules({"STREET-01": {}}) == ["02", "04", "05"]
    prompt = build_prompt("Test", "https://maps.google.com/example", {"STREET-01": {"attribution": "team"}},
                          ["04"], flow_street_id="STREET-01")
    assert "do not fetch" in prompt.lower()
    assert "Selected street image for any Flow prompt: STREET-01" in prompt
    assert "# 04 Walkability" in prompt
    assert "# 03 Mobility" not in prompt


def test_saved_demo_validates_and_exports():
    ids = {item["image_id"] for item in CASE["inputs"]}
    report = validate_report(CASE["report"], list(MODULES), ids)
    markdown = markdown_report("Synthetic teaching case", "Demo — saved synthetic sample",
                               {item["image_id"]: item for item in CASE["inputs"]}, report,
                               [{"finding_id": "M04-F01", "correction": "Field review pending", "reviewer": "Student"}])
    assert "## 07 Urban Design Recommendations" in markdown
    assert "M04-F01: Field review pending" in markdown
    assert "SAVED" not in markdown  # mode is explicit in the file header
    assert "Mode: Demo — saved synthetic sample" in markdown
    assert "Location cue:" in markdown
    assert "Support / cross-check:" in markdown
    assert "## Verify on site" in markdown
    assert verify_on_site(report)


def test_invalid_image_id_and_support_ids_are_blocked():
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][0]["findings"][0]["image_id"] = "STREET-99"
    with pytest.raises(ReportError, match="not supplied"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][0]["findings"][0]["supporting_image_ids"] = ["SAT", "STREET-99"]
    with pytest.raises(ReportError, match="supporting image IDs"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})


def test_recommendation_requires_diagnosis_and_its_underlying_findings():
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][6]["findings"][0]["reference_ids"] = ["M04-F01"]
    with pytest.raises(ReportError, match="must cite a diagnosis"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][6]["findings"][2]["reference_ids"] = ["M06-F03", "M01-F01"]
    with pytest.raises(ReportError, match="underlying findings"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})


def test_bad_downstream_reference_is_blocked():
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][5]["findings"][0]["reference_ids"] = ["M99-F01"]
    with pytest.raises(ReportError, match="earlier finding IDs"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][6]["findings"][1]["reference_ids"] = ["M07-F01"]
    with pytest.raises(ReportError, match="earlier finding IDs"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})


def test_walkability_requires_one_card_per_photo():
    report = json.loads(json.dumps(CASE["report"]))
    report["sections"][3]["table"] = []
    with pytest.raises(ReportError, match="one card"):
        validate_report(report, list(MODULES), {"SAT", "MAP", "STREET-01"})


def test_upstream_change_invalidates_downstream_sections():
    changed = {"overview": "Updated", "sections": [CASE["report"]["sections"][0]]}
    merged = merge_sections(CASE["report"], changed)
    assert [section["module_id"] for section in merged["sections"]] == ["01", "02", "03", "04", "05"]


def test_missing_key_and_mock_quota_make_no_fallback():
    calls = []
    def unused_transport(payload, key):
        calls.append(payload)
        return {}
    with pytest.raises(GeminiUnavailable, match="missing"):
        analyze("prompt", {}, "", transport=unused_transport)
    assert calls == []
    assert "quota is exhausted" in classify_error(429)
    assert "unavailable" in classify_error(404)
    def quota_transport(payload, key):
        calls.append(payload)
        raise GeminiUnavailable(classify_error(429))
    with pytest.raises(GeminiUnavailable, match="quota is exhausted"):
        analyze("prompt", {}, "mock-key", transport=quota_transport)
    assert len(calls) == 1


def test_mock_http_quota_response(monkeypatch):
    calls = []
    def fake_urlopen(request, timeout):
        calls.append(request)
        raise HTTPError(request.full_url, 429, "quota", Message(), None)
    monkeypatch.setattr(gemini, "urlopen", fake_urlopen)
    with pytest.raises(GeminiUnavailable, match="quota is exhausted"):
        gemini._post({"model": "gemini-3.5-flash-lite", "input": []}, "mock-key")
    assert len(calls) == 1


def test_full_report_uses_one_structured_transport_call():
    calls = []
    def fake_transport(payload, key):
        calls.append(payload)
        return {"output_text": json.dumps(CASE["report"])}
    result = analyze("prompt", {"SAT": {"bytes": b"fake", "mime_type": "image/jpeg"}},
                     "mock-key", transport=fake_transport)
    assert result["sections"][-1]["module_id"] == "07"
    assert len(calls) == 1
    assert calls[0]["response_format"]["mime_type"] == "application/json"
    assert calls[0]["store"] is False
