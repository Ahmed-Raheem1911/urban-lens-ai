"""Small reusable navigation/context components."""

import streamlit as st
from . import session_bundle as bundle


def synthetic():
    from .spatial import convert

    d = convert(
        {
            "elements": [
                {
                    "type": "node",
                    "id": 1,
                    "lat": 30.04444,
                    "lon": 31.23583,
                    "tags": {"amenity": "school", "name": "Fictional school"},
                }
            ]
        },
        30.04444,
        31.23583,
        250,
    )
    # Deliberately simple illustrative geometry, explicitly synthetic everywhere.
    from shapely.geometry import box, mapping
    from .spatial import study_area, transform

    b, _, unproject, _ = study_area(30.04444, 31.23583, 250)
    x, y = b.centroid.coords[0]
    for i in range(4):
        geom = transform(
            unproject, box(x - 120 + i * 60, y + 20, x - 80 + i * 60, y + 100)
        )
        d["layers"]["Buildings"].append(
            {
                "type": "Feature",
                "geometry": mapping(geom),
                "properties": {
                    "osm_id": f"way/{i + 1}",
                    "osm_type": "way",
                    "tags": {"building": "yes"},
                    "geometry_type": "Polygon",
                    "area_m2": 3200,
                },
            }
        )
    d["metadata"].update(
        sample=True,
        site_name="Synthetic teaching block",
        extracted_at="2026-01-01T00:00:00+00:00",
        attribution="Synthetic teaching fixture; not a real-world extraction",
    )
    return d


def saved_controls():
    with st.sidebar.expander("Presentation & saved sessions"):
        presentation = st.checkbox("Presentation Mode", key="presentation_mode")
        uploaded = st.file_uploader(
            "Load saved analysis (.json)", type=["json"], key="session_import"
        )
        if (
            st.button("Restore saved analysis", disabled=uploaded is None)
            and uploaded is not None
        ):
            try:
                data, result = bundle.loads(uploaded.getvalue())
                install(data, result, "saved")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if st.button("Load Synthetic Demo"):
            install(synthetic(), {}, "sample")
            st.rerun()
        data = st.session_state.get("spatial_data")
        if data:
            from .gemini import server_key

            try:
                blob = bundle.dumps(
                    data,
                    st.session_state.get("spatial_agent_result", {}),
                    server_key(st.secrets),
                )
                st.download_button(
                    "Save analysis session",
                    blob,
                    "urban_lens_session.json",
                    "application/json",
                )
            except (ValueError, TypeError, KeyError):
                st.warning(
                    "Session cannot be exported. Review dataset geometry and evidence."
                )
    return presentation


def install(data, result, origin):
    from .spatial_analysis_ui import identity

    st.session_state.spatial_data = data
    st.session_state.spatial_site = tuple(data["metadata"]["coordinates"])
    st.session_state.spatial_name = data["metadata"].get("site_name", "Saved site")
    st.session_state.study_radius = data["metadata"]["radius_m"]
    st.session_state.analysis_identity = identity(data)
    st.session_state.spatial_agent_result = result
    st.session_state.session_origin = origin
    st.session_state.pop("agent_last_failure", None)


def context():
    data = st.session_state.get("spatial_data")
    if not data:
        st.caption(
            "Select site → Spatial data → Calculations → Maps → AI tools → Board"
        )
        return
    m = data["metadata"]
    current = tuple(m["coordinates"]) == tuple(
        st.session_state.get("spatial_site", m["coordinates"])
    ) and m["radius_m"] == st.session_state.get("study_radius", m["radius_m"])
    status = (
        "SYNTHETIC DEMO"
        + (
            " · Saved analysis"
            if st.session_state.get("session_origin") == "saved"
            else ""
        )
        if m.get("sample")
        else (
            "Previous site"
            if not current
            else "Saved analysis"
            if st.session_state.get("session_origin") == "saved"
            else "Provisional"
        )
    )
    with st.container(border=True):
        st.markdown(f"**{m.get('site_name', 'Study site')}** · {status}")
        st.caption(
            f"{m['coordinates'][0]:.6f}, {m['coordinates'][1]:.6f} · {m['radius_m']} m · {m['extracted_at']} · {m.get('attribution', 'OpenStreetMap contributors')}"
        )


def journey():
    with st.sidebar.expander("Project journey"):
        st.write(
            "V1 — Image-based urban interpretation.\n\nV2 — Structured modules and evidence validation.\n\nV4.1 — User-triggered spatial data acquisition.\n\nV4.2 — Computed metrics, maps and bounded AI tool use."
        )
        st.caption(
            "Site → Spatial Data → Calculations → Maps → AI Tools → Board. Acquisition is explicit; calculations/maps/board are deterministic. Gemini selects tools and interprets returned evidence."
        )
