import io
import json
import math
import zipfile

import pytest
import requests
from shapely.geometry import shape

from urbanlens import spatial as s


def test_metric_area_and_coordinates():
    boundary, _project, _unproject, crs = s.study_area(30.04444, 31.23583, 250)
    assert boundary.area == pytest.approx(math.pi * 250**2, rel=0.001)
    assert crs == "EPSG:32636"
    with pytest.raises(s.SpatialError):
        s.study_area(91, 0, 250)
    with pytest.raises(s.SpatialError):
        s.study_area(float("nan"), 0, 250)


def test_empty_and_exports():
    data = s.convert({"elements": []}, 30.04444, 31.23583, 250)
    assert not any(data["layers"].values())
    csv_data, zip_data = s.exports(data)
    assert "osm_id" in csv_data
    with zipfile.ZipFile(io.BytesIO(zip_data)) as archive:
        assert "original_osm.json" in archive.namelist()


def test_polygons_holes_duplicates_clipping_and_missing_height(monkeypatch):
    polygon = {
        "type": "Polygon",
        "coordinates": [
            [
                [31.233, 30.043],
                [31.238, 30.043],
                [31.238, 30.046],
                [31.233, 30.046],
                [31.233, 30.043],
            ],
            [
                [31.235, 30.044],
                [31.236, 30.044],
                [31.236, 30.045],
                [31.235, 30.045],
                [31.235, 30.044],
            ],
        ],
    }
    feature = {
        "type": "Feature",
        "geometry": polygon,
        "properties": {"id": 10, "type": "relation", "tags": {"building": "yes"}},
    }
    monkeypatch.setattr(
        s.osm2geojson, "json2geojson", lambda raw: {"features": [feature, feature]}
    )
    data = s.convert({"elements": []}, 30.04444, 31.23583, 250)
    buildings = data["layers"]["Buildings"]
    assert len(buildings) == 1
    assert "height" not in buildings[0]["properties"]["tags"]
    assert shape(buildings[0]["geometry"]).is_valid
    assert len(shape(buildings[0]["geometry"]).interiors) == 1
    assert buildings[0]["properties"]["area_m2"] < data["metadata"]["area_m2"]


def test_timeout(monkeypatch):
    def fail(*args, **kwargs):
        raise requests.Timeout()

    monkeypatch.setattr(s.requests, "request", fail)
    with pytest.raises(s.SpatialError, match="timeout"):
        s.request_json("https://example.invalid", {}, interval=0)


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
def test_service_errors(monkeypatch, code):
    class Response:
        status_code = code

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(s.requests, "request", lambda *a, **k: Response())
    with pytest.raises(s.SpatialError, match=str(code)):
        s.request_json("https://example.invalid", {}, interval=0)


def test_osm_multipolygon_relation():
    def coords(points):
        return [{"lon": x, "lat": y} for x, y in points]

    outer = coords(
        [
            (31.234, 30.044),
            (31.237, 30.044),
            (31.237, 30.046),
            (31.234, 30.046),
            (31.234, 30.044),
        ]
    )
    inner = coords(
        [
            (31.235, 30.0445),
            (31.236, 30.0445),
            (31.236, 30.045),
            (31.235, 30.045),
            (31.235, 30.0445),
        ]
    )
    raw = {
        "elements": [
            {
                "type": "relation",
                "id": 50,
                "tags": {"type": "multipolygon", "building": "yes"},
                "members": [
                    {"type": "way", "ref": 1, "role": "outer", "geometry": outer},
                    {"type": "way", "ref": 2, "role": "inner", "geometry": inner},
                ],
            }
        ]
    }
    data = s.convert(raw, 30.04444, 31.23583, 500)
    assert len(data["layers"]["Buildings"]) == 1
    assert shape(data["layers"]["Buildings"][0]["geometry"]).area > 0
    assert len(shape(data["layers"]["Buildings"][0]["geometry"]).interiors) == 1


def test_invalid_geometry_repair(monkeypatch):
    f = {
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [31.234, 30.044],
                    [31.236, 30.046],
                    [31.234, 30.046],
                    [31.236, 30.044],
                    [31.234, 30.044],
                ]
            ],
        },
        "properties": {"type": "way", "id": 1, "tags": {"building": "yes"}},
    }
    monkeypatch.setattr(s.osm2geojson, "json2geojson", lambda raw: {"features": [f]})
    result = s.convert({"elements": []}, 30.04444, 31.23583, 500)
    assert result["metadata"]["warnings"]
    assert shape(result["layers"]["Buildings"][0]["geometry"]).is_valid


def test_rate_limit(monkeypatch):
    waits = []
    monkeypatch.setattr(s.time, "sleep", lambda duration: waits.append(duration))
    monkeypatch.setattr(s.time, "monotonic", lambda: 10.0)
    s._last["rate-test"] = 9.5

    class Response:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, n):
            yield b"[]"

    monkeypatch.setattr(s.requests, "request", lambda *a, **k: Response())
    assert s.request_json("rate-test", {}, interval=1.1) == []
    assert waits == pytest.approx([0.6])


def test_spatial_session_preserves_success_on_failure(monkeypatch):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    from urbanlens import spatial_ui

    calls = []
    dataset = s.convert(
        {
            "elements": [
                {
                    "type": "node",
                    "id": 1,
                    "lat": 30.04444,
                    "lon": 31.23583,
                    "tags": {"amenity": "school"},
                }
            ]
        },
        30.04444,
        31.23583,
        500,
    )

    def fake(*args):
        calls.append(args)
        if len(calls) > 1:
            raise s.SpatialError("HTTP 429")
        return dataset

    monkeypatch.setattr(spatial_ui, "cached_extract", fake)
    monkeypatch.setattr(spatial_ui, "st_folium", lambda *a, **k: {})
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    assert not calls
    next(b for b in app.button if b.label == "Extract Urban Data").click().run()
    assert not app.exception
    assert len(calls) == 1
    app.run()
    assert len(calls) == 1
    next(b for b in app.button if b.label == "Extract Urban Data").click().run()
    assert app.error
    assert app.session_state.spatial_data["layers"] == dataset["layers"]
    assert app.session_state.spatial_data["metadata"]["site_name"] == "Tahrir Square"
    app.select_slider[0].set_value(250).run()
    assert len(calls) == 2
    assert any("stale" in warning.value for warning in app.warning)


def test_geocoder_explicit_configuration_and_cache(monkeypatch):
    monkeypatch.delenv("URBANLENS_GEOCODER_URL", raising=False)
    with pytest.raises(s.SpatialError, match="configure"):
        s.geocode("Tahrir")
    monkeypatch.setenv("URBANLENS_GEOCODER_URL", "https://geocoder.invalid/search")
    calls = []

    def response(*args, **kwargs):
        calls.append(args)
        return [{"lat": "30.04444", "lon": "31.23583", "display_name": "Tahrir"}]

    monkeypatch.setattr(s, "request_json", response)
    monkeypatch.setattr(s, "_cache", {})
    assert s.geocode(" Tahrir ") == s.geocode("tahrir")
    assert len(calls) == 1


def test_wgs84_exports_and_raw_source():
    raw = {
        "elements": [
            {
                "type": "node",
                "id": 1,
                "lat": 30.04444,
                "lon": 31.23583,
                "tags": {"amenity": "school"},
            }
        ]
    }
    data = s.convert(raw, 30.04444, 31.23583, 250)
    csv_data, zip_data = s.exports(data)
    assert "node/1" in csv_data
    with zipfile.ZipFile(io.BytesIO(zip_data)) as archive:
        feature = json.loads(archive.read("Education.geojson"))["features"][0]
        assert feature["geometry"]["coordinates"] == pytest.approx(
            [31.23583, 30.04444], abs=1e-9
        )
        assert json.loads(archive.read("original_osm.json")) == raw
        assert "attribution" in json.loads(archive.read("metadata.json"))


def test_malformed_source():
    with pytest.raises(s.SpatialError, match="elements"):
        s.convert({}, 30, 31, 250)
