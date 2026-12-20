import json
import pytest
from shapely.geometry import box, mapping, LineString
from urbanlens.spatial import convert, study_area, transform
from urbanlens.spatial_metrics import calculate_metrics
from urbanlens.spatial_render import render_analysis_map, build_analysis_sheet
from urbanlens.spatial_agent import run_agent


@pytest.fixture
def data():
    d = convert({"elements": []}, 30.04444, 31.23583, 250)
    boundary, _, unproject, _ = study_area(30.04444, 31.23583, 250)
    x, y = boundary.centroid.coords[0]

    def feature(i, g, tags):
        return {
            "type": "Feature",
            "geometry": mapping(transform(unproject, g)),
            "properties": {
                "osm_id": "way/" + str(i),
                "osm_type": "way",
                "tags": tags,
                "geometry_type": g.geom_type,
            },
        }

    a = feature(1, box(x, y, x + 100, y + 100), {"building": "yes"})
    b = feature(2, box(x + 50, y, x + 150, y + 100), {"building": "yes"})
    d["layers"]["Buildings"] = [a, b, a]
    d["layers"]["Local roads"] = [
        feature(3, LineString([(x - 100, y), (x + 100, y)]), {"highway": "residential"})
    ] * 2
    return d


def test_known_union_and_lengths(data):
    m = {r["Metric_ID"]: r for r in calculate_metrics(data)}
    assert m["M-BUILDING-COVER"]["value"] == pytest.approx(
        15000 / data["metadata"]["area_m2"] * 100
    )
    assert m["M-ROAD-LENGTH"]["value"] == pytest.approx(200)
    assert m["M-BUILDING-COUNT"]["value"] == 2
    assert m["M-GREEN-COVER"]["status"] == "unavailable"
    assert m["M-BUILDING-COVER"]["status"] == "provisional"


def test_artifacts(data):
    out = render_analysis_map(data, "Figure-ground")
    assert out["png"].startswith(b"\x89PNG")
    assert b"<svg" in out["svg"]
    sheet = build_analysis_sheet(data)
    assert sheet["pdf"].startswith(b"%PDF")
    assert sheet["png"].startswith(b"\x89PNG")


def transport(actions, seen):
    def call(payload, key):
        seen.append(payload)
        return {"output_text": json.dumps(actions.pop(0))}

    return call


def action(tool, findings=None, view=""):
    return dict(
        tool=tool, view=view, purpose="Review mapped data", findings=findings or []
    )


def test_agent_adapts_and_validates_references(data):
    seen = []
    f = dict(
        Finding_ID="F1",
        claim="Coverage is mapped",
        classification="computed",
        references=["M-BUILDING-COVER"],
        confidence="Computed from polygons",
        limitations="Incomplete OSM",
        verification="Site check",
    )
    invalid = {**f, "Finding_ID": "F2", "references": ["fabricated"]}
    result = run_agent(
        data,
        "greenery",
        "mock",
        transport=transport(
            [
                action("inspect_dataset"),
                action("calculate_metrics"),
                action("finish", [f, invalid]),
            ],
            seen,
        ),
    )
    assert len(result["findings"]) == 1 and result["withheld"]
    assert "missing_layers" in seen[1]["input"]
    assert "M-BUILDING-COVER" in seen[2]["input"]
    assert result["calls"] == 3 and not result["limit_reached"]


@pytest.mark.parametrize(
    "item",
    [
        action("shell"),
        action("render_analysis_map", view="arbitrary"),
        {**action("inspect_dataset"), "url": "bad"},
    ],
)
def test_invalid_actions(data, item):
    r = run_agent(data, "test", "mock", transport=transport([item], []))
    assert r["trace"][0]["status"] == "failed"


def test_limits_and_no_key(data):
    r = run_agent(
        data,
        "test",
        "mock",
        max_calls=1,
        transport=transport([action("inspect_dataset")], []),
    )
    assert r["calls"] == 1 and not r["limit_reached"]
    assert r["trace"][-1]["error_category"] == "tool_arguments"
    with pytest.raises(ValueError):
        run_agent(data, "test", "mock", max_calls=4)
    with pytest.raises(Exception):
        run_agent(data, "test", "", transport=lambda *a: pytest.fail("called"))


def test_boundary_holes_and_tree_exclusion(data):
    from shapely.geometry import Polygon

    b, _, unproject, _ = study_area(30.04444, 31.23583, 250)
    x, y = b.centroid.coords[0]
    g = Polygon(
        [(x, y), (x + 100, y), (x + 100, y + 100), (x, y + 100)],
        holes=[
            [(x + 20, y + 20), (x + 20, y + 40), (x + 40, y + 40), (x + 40, y + 20)]
        ],
    )
    data["layers"]["Green"] = [
        {
            "geometry": mapping(transform(unproject, g)),
            "properties": {"osm_id": "way/green", "tags": {"leisure": "park"}},
        }
    ]
    m = {r["Metric_ID"]: r for r in calculate_metrics(data)}
    assert m["M-GREEN-COVER"]["value"] == pytest.approx(9600 / b.area * 100)
    data["layers"]["Green"][0]["properties"]["tags"] = {"natural": "tree"}
    assert (
        next(r for r in calculate_metrics(data) if r["Metric_ID"] == "M-GREEN-COVER")[
            "value"
        ]
        is None
    )
    data["layers"]["Buildings"][0]["geometry"] = mapping(
        transform(unproject, box(x - 500, y - 500, x + 500, y + 500))
    )
    assert (
        next(
            r for r in calculate_metrics(data) if r["Metric_ID"] == "M-BUILDING-COVER"
        )["value"]
        <= 100.000001
    )


def test_ui_reruns_do_not_call_agent(data, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import urbanlens.spatial_agent as agent

    monkeypatch.setattr(
        agent, "_post", lambda *a: pytest.fail("Unexpected Gemini call")
    )
    script = "from urbanlens.spatial_analysis_ui import render\nimport streamlit as st\nrender(st.session_state['fixture'])"
    app = AppTest.from_string(script)
    app.session_state["fixture"] = data
    app.run(timeout=30)
    assert not app.exception
    app.selectbox[0].set_value("Figure-ground").run(timeout=30)
    app.run(timeout=30)
    assert not app.exception
