import json
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError

import pytest

from urbanlens.core import (MODULES, ReportError, available_modules, build_prompt, load_modules,
                            markdown_report, merge_sections, missing_inputs, process_report,
                            safe_debug_json, validate_report, verify_on_site)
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
    assert 'Uploaded image IDs (the only permitted image_id values): ["STREET-01"]' in prompt
    assert 'Street image IDs requiring exactly one Module 04 table card each: ["STREET-01"]' in prompt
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


def test_valid_report_has_no_review_flags():
    result = process_report(CASE["report"], list(MODULES), {"SAT", "MAP", "STREET-01"})
    assert not result["_review_issues"]
    assert all(not section["_review_issues"] for section in result["sections"])
    assert len(result["sections"][3]["table"]) == 1


def test_missing_walkability_card_keeps_other_card_visible():
    result = process_report(CASE["report"], list(MODULES), {"SAT", "MAP", "STREET-01", "STREET-02"})
    walk = result["sections"][3]
    assert [row["image_id"] for row in walk["table"]] == ["STREET-01"]
    assert walk["_missing_cards"] == ["STREET-02"]
    assert any("STREET-02" in issue for issue in walk["_review_issues"])
    assert result["sections"][0]["findings"]


def test_duplicate_walkability_cards_are_not_silently_selected():
    raw = json.loads(json.dumps(CASE["report"]))
    raw["sections"][3]["table"].append(json.loads(json.dumps(raw["sections"][3]["table"][0])))
    result = process_report(raw, list(MODULES), {"SAT", "MAP", "STREET-01"})
    walk = result["sections"][3]
    assert walk["table"] == []
    assert walk["_missing_cards"] == ["STREET-01"]
    assert any("Duplicate walkability cards" in issue for issue in walk["_review_issues"])


def test_bad_diagnosis_reference_omits_only_it_and_dependents():
    raw = json.loads(json.dumps(CASE["report"]))
    raw["sections"][5]["findings"][1]["reference_ids"] = ["M04-F99"]
    original = json.loads(json.dumps(raw))
    result = process_report(raw, list(MODULES), {"SAT", "MAP", "STREET-01"})
    assert raw == original  # post-processing does not alter the debugging copy
    assert "M06-F02" not in {f["id"] for f in result["sections"][5]["findings"]}
    assert "M07-F02" not in {f["id"] for f in result["sections"][6]["findings"]}
    assert "M06-F01" in {f["id"] for f in result["sections"][5]["findings"]}
    assert "M07-F01" in {f["id"] for f in result["sections"][6]["findings"]}
    assert any("M06-F02" in issue for issue in result["sections"][5]["_review_issues"])


def test_single_module_uses_only_current_site_prior_findings():
    prior = process_report(CASE["report"], list(MODULES), {"SAT", "MAP", "STREET-01"})
    incoming = {"overview": "Review", "sections": [CASE["report"]["sections"][5]]}
    allowed = process_report(incoming, ["06"], {"SAT", "MAP", "STREET-01"}, prior)
    assert {f["id"] for f in allowed["sections"][0]["findings"]} == {"M06-F01", "M06-F02", "M06-F03"}
    unsupported = process_report(incoming, ["06"], {"SAT", "MAP", "STREET-01"})
    assert unsupported["sections"][0]["findings"] == []
    assert any("earlier finding IDs" in issue for issue in unsupported["sections"][0]["_review_issues"])


def test_duplicate_ids_and_missing_module_are_flagged_without_new_evidence():
    raw = json.loads(json.dumps(CASE["report"]))
    raw["sections"][3]["findings"].append(json.loads(json.dumps(raw["sections"][3]["findings"][0])))
    raw["sections"] = [s for s in raw["sections"] if s["module_id"] != "03"]
    result = process_report(raw, list(MODULES), {"SAT", "MAP", "STREET-01"})
    assert result["sections"][2]["findings"] == []
    assert any("Module 03 missing" in issue for issue in result["sections"][2]["_review_issues"])
    assert result["sections"][3]["findings"] == []
    assert any("duplicate finding ID" in issue for issue in result["sections"][3]["_review_issues"])
    assert "M07-F01" not in {f["id"] for f in result["sections"][6]["findings"]}


def test_original_response_export_redacts_server_key_without_mutation():
    raw = {"overview": "mock-secret appeared in an echo", "sections": []}
    text = safe_debug_json(raw, "mock-secret")
    assert "mock-secret" not in text
    assert "[REDACTED]" in text
    assert raw["overview"].startswith("mock-secret")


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
                     "mock-key", transport=fake_transport, selected=list(MODULES))
    assert result["sections"][-1]["module_id"] == "07"
    assert len(calls) == 1
    assert calls[0]["response_format"]["mime_type"] == "application/json"
    assert calls[0]["response_format"]["schema"]["properties"]["sections"]["items"]["properties"]["findings"]["items"]["properties"]["image_id"]["enum"] == ["SAT"]
    assert calls[0]["store"] is False
