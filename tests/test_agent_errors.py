"""Documented REST shapes and credential-safe failure reporting; no network."""

import io
import json
from urllib.error import HTTPError, URLError
import pytest
from urbanlens import gemini as g
from urbanlens import spatial_agent as agent
from test_spatial_v42 import data, action


def envelope(value):
    return {
        "status": "completed",
        "steps": [
            {
                "type": "model_output",
                "content": [{"type": "text", "text": json.dumps(value)}],
            }
        ],
    }


def test_shared_parser_ignores_other_steps():
    response = envelope({"answer": 42})
    response["steps"].insert(
        0,
        {"type": "user_input", "content": [{"type": "text", "text": "not final JSON"}]},
    )
    response["steps"].insert(
        0, {"type": "thought", "content": [{"type": "text", "text": "private"}]}
    )
    assert g.parse_response(response) == {"answer": 42}


@pytest.mark.parametrize(
    "response,category",
    [
        ({}, "empty_output"),
        ({"steps": []}, "empty_output"),
        ({"steps": [{"type": "model_output", "content": []}]}, "empty_output"),
        ({"output_text": "broken secret"}, "json_parse"),
        ({"steps": None}, "response_schema"),
        (
            {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": None}],
                    }
                ]
            },
            "response_schema",
        ),
        ({"status": "failed"}, "response_status"),
    ],
)
def test_parser_failures(response, category):
    with pytest.raises(g.GeminiUnavailable) as error:
        g.parse_response(response)
    assert error.value.category == category
    assert "broken secret" not in str(error.value)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
def test_http_errors(status, monkeypatch):
    def fail(*a, **k):
        raise HTTPError(
            "https://secret.invalid",
            status,
            "Authorization: secret",
            {"Authorization": "secret"},
            io.BytesIO(b"secret"),
        )

    monkeypatch.setattr(g, "urlopen", fail)
    with pytest.raises(g.GeminiUnavailable) as error:
        g._post({}, "secret")
    assert error.value.category == "api_http" and error.value.status == status
    assert str(status) in str(error.value) and "secret" not in str(error.value)


def test_network_and_invalid_http_json(monkeypatch):
    def fail(*a, **k):
        raise URLError("Authorization: secret")

    monkeypatch.setattr(g, "urlopen", fail)
    with pytest.raises(g.GeminiUnavailable) as error:
        g._post({}, "secret")
    assert error.value.category == "network" and "secret" not in str(error.value)
    monkeypatch.setattr(g, "urlopen", lambda *a, **k: io.BytesIO(b"not json secret"))
    with pytest.raises(g.GeminiUnavailable) as error:
        g._post({}, "secret")
    assert error.value.category == "response_json"


@pytest.mark.parametrize(
    "value,category",
    [
        ([], "action_schema"),
        ({}, "action_schema"),
        ({**action("inspect_dataset"), "tool": []}, "action_schema"),
        (action("shell"), "tool_arguments"),
        (action("render_analysis_map", view="bad"), "tool_arguments"),
        ({**action("inspect_dataset"), "findings": "bad"}, "action_schema"),
    ],
)
def test_action_errors(data, value, category):
    result = agent.run_agent(
        data, "test", "secret", transport=lambda *a: envelope(value)
    )
    assert result["trace"][-1]["error_category"] == category
    assert result["calls"] == 1 and not result["limit_reached"]
    assert "secret" not in str(result)


def test_local_tool_failure_retains_partial_findings_and_artifacts(data, monkeypatch):
    finding = dict(
        Finding_ID="F1",
        claim="Mapped polygon coverage",
        classification="computed",
        references=["M-BUILDING-COVER"],
        confidence="Computed",
        limitations="Incomplete data",
        verification="Review site",
    )
    actions = iter(
        [
            action("calculate_metrics"),
            {
                "tools": [
                    {
                        "tool": "render_analysis_map",
                        "view": "Figure-ground",
                        "purpose": "Render evidence",
                    },
                    {
                        "tool": "request_additional_evidence",
                        "view": "",
                        "purpose": "Check missing evidence",
                    },
                ],
                "findings": [finding],
                "evidence_needed": "",
            },
            action("finish"),
        ]
    )
    monkeypatch.setattr(agent, "render_analysis_map", lambda *a: {"png": b"cached map"})

    def fail(*a):
        raise RuntimeError("Authorization: secret")

    monkeypatch.setattr(agent, "inspect_dataset", fail)
    result = agent.run_agent(
        data, "test", "secret", transport=lambda *a: envelope(next(actions))
    )
    assert result["trace"][-1]["error_category"] == "local_tool"
    assert result["trace"][-1]["tool"] == "request_additional_evidence"
    assert result["findings"] == [finding]
    assert result["artifacts"]["Figure-ground"]["png"] == b"cached map"
    assert not result["limit_reached"] and "secret" not in str(result)


def test_image_workflow_uses_documented_shape():
    captured = []

    def transport(payload, key):
        captured.append(payload)
        return envelope({"sections": []})

    assert g.analyze("test", {}, "secret", transport=transport) == {"sections": []}
    assert captured[0]["response_format"]["type"] == "text"
    assert captured[0]["response_format"]["mime_type"] == "application/json"
    assert "schema" in captured[0]["response_format"]


@pytest.mark.parametrize(
    "error,category",
    [
        (g.GeminiUnavailable("secret raw body", "api_http", 429), "api_http"),
        (g.GeminiUnavailable("secret URL", "network"), "network"),
    ],
)
def test_api_categories_reach_trace(data, error, category):
    calls = []

    def fail(*args):
        calls.append(1)
        raise error

    result = agent.run_agent(data, "test", "secret", transport=fail)
    assert len(calls) == 1
    assert result["trace"][-1]["error_category"] == category
    assert "secret" not in str(result)
    if category == "api_http":
        assert "429" in result["trace"][-1]["summary"]


def test_ui_error_callout_and_exports(data):
    from streamlit.testing.v1 import AppTest

    script = "from urbanlens.spatial_analysis_ui import render\nimport streamlit as st\nrender(st.session_state['fixture'])"
    app = AppTest.from_string(script)
    app.session_state["fixture"] = data
    app.run(timeout=30)
    app.session_state["spatial_agent_result"] = {
        "trace": [
            {
                "tool": "agent",
                "status": "failed",
                "error_category": "api_http",
                "summary": "HTTP 429: quota exhausted. Check quota later.",
            }
        ],
        "findings": [],
        "withheld": [],
        "limit_reached": False,
    }
    app.run(timeout=30)
    assert not app.exception
    assert any("HTTP 429" in error.value for error in app.error)
    assert any("Download A3 sheet PDF" == b.label for b in app.get("download_button"))
