import json
import pytest
from test_spatial_v42 import data
from urbanlens.spatial_agent import run_agent, validate_action
from urbanlens.session_bundle import dumps, loads
from urbanlens.presentation import synthetic


def batch(*tools, findings=None):
    return {
        "tools": [
            {"tool": t, "view": v, "purpose": "Review mapped evidence"}
            for t, v in tools
        ],
        "findings": findings or [],
        "evidence_needed": "",
    }


def transport(actions, seen):
    def call(payload, key):
        seen.append(payload)
        return {
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": json.dumps(actions.pop(0))}],
                }
            ]
        }

    return call


def test_reserved_synthesis_and_order(data, monkeypatch):
    import urbanlens.spatial_agent as agent

    monkeypatch.setattr(agent, "render_analysis_map", lambda *a: {"png": b"png"})
    seen = []
    f = {
        "Finding_ID": "F1",
        "claim": "Mapped buildings occupy study area",
        "classification": "computed",
        "references": ["M-BUILDING-COVER"],
        "confidence": "Computed union",
        "limitations": "OSM incomplete",
        "verification": "Check footprints",
    }
    r = run_agent(
        data,
        "urban form",
        "mock",
        transport=transport(
            [
                batch(
                    ("render_analysis_map", "Figure-ground"),
                    ("calculate_metrics", ""),
                    ("inspect_dataset", ""),
                ),
                batch(("calculate_metrics", "")),
                batch(findings=[f]),
            ],
            seen,
        ),
    )
    assert r["calls"] == 3 and r["tool_executions"] == 4
    assert [t["tool"] for t in r["trace"][:3]] == [
        "inspect_dataset",
        "calculate_metrics",
        "render_analysis_map",
    ]
    assert r["trace"][3]["status"] == "cached"
    assert r["findings"] == [f]
    assert (
        "FINAL SYNTHESIS" in seen[2]["input"] and "M-BUILDING-COVER" in seen[2]["input"]
    )


@pytest.mark.parametrize(
    "bad",
    [
        batch(("shell", "")),
        batch(("render_analysis_map", "bad")),
        {
            **batch(),
            "tools": [
                {"tool": "inspect_dataset", "view": "", "purpose": "x", "url": "bad"}
            ],
        },
        batch(*[("inspect_dataset", "")] * 7),
    ],
)
def test_batch_validation(bad):
    with pytest.raises(Exception):
        validate_action(bad)


def test_six_tools_and_synthesis_limit(data):
    seen = []
    r = run_agent(
        data,
        "test",
        "mock",
        transport=transport(
            [
                batch(*[("inspect_dataset", "")] * 6),
                batch(("calculate_metrics", "")),
                batch(),
            ],
            seen,
        ),
    )
    assert r["tool_executions"] == 6 and r["calls"] == 3
    assert len(r["trace"]) == 6
    assert r["trace"][-1]["status"] == "cached"


def test_bundle_round_trip_and_secret_exclusion(data):
    data["metadata"]["api_key"] = "private-value"
    data["source"]["headers"] = {"Authorization": "secret"}
    blob = dumps(
        data,
        {"question": "name", "findings": [], "trace": [], "api_key": "private-value"},
    )
    assert b"private-value" not in blob and b"Authorization" not in blob
    restored, result = loads(blob)
    assert restored["metadata"]["coordinates"] == data["metadata"]["coordinates"]
    from shapely.geometry import shape

    for layer, fs in data["layers"].items():
        assert len(restored["layers"][layer]) == len(fs)
        for original, saved in zip(fs, restored["layers"][layer]):
            assert shape(original["geometry"]).equals(shape(saved["geometry"]))
            assert original["properties"]["osm_id"] == saved["properties"]["osm_id"]
    assert result["question"] == "name"
    assert json.loads(blob)["format"] == "urban-lens-session/1"


@pytest.mark.parametrize(
    "blob", [b"not json", b"{}", b'{"format":"unknown"}', b"x" * 20_000_001]
)
def test_invalid_import(blob):
    with pytest.raises(ValueError):
        loads(blob)


def test_invalid_geometry_import():
    d = synthetic()
    p = json.loads(dumps(d))
    p["dataset"]["layers"]["Buildings"][0]["geometry"]["coordinates"] = [
        [[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]
    ]
    with pytest.raises(ValueError):
        loads(json.dumps(p).encode())


def test_saved_sample_label():
    d = synthetic()
    r, _ = loads(dumps(d))
    assert r["metadata"]["sample"] is True


def test_presentation_navigation_no_calls(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from urbanlens import spatial_ui, spatial_agent

    monkeypatch.setattr(
        spatial_ui, "cached_extract", lambda *a: pytest.fail("Unexpected extraction")
    )
    monkeypatch.setattr(
        spatial_agent, "_post", lambda *a: pytest.fail("Unexpected Gemini call")
    )
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run(
        timeout=30
    )
    next(b for b in app.button if b.label == "Load Synthetic Demo").click().run(
        timeout=30
    )
    app.sidebar.radio[0].set_value("Analysis Maps").run(timeout=30)
    assert not app.exception
    app.sidebar.checkbox[0].check().run(timeout=30)
    app.sidebar.radio[0].set_value("Analysis Board").run(timeout=30)
    assert not app.exception
    assert any(b.label == "Save analysis session" for b in app.get("download_button"))
