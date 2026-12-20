"""Presentation layouts sharing deterministic caches and saved spatial state."""

import hashlib
import json
import os
import streamlit as st
from .gemini import server_key, DEFAULT_MODEL, GeminiUnavailable
from .spatial_metrics import calculate_metrics, inspect_dataset, features
from .spatial_render import render_analysis_map, build_analysis_sheet, VIEWS
from .spatial_agent import run_agent


@st.cache_data(max_entries=10, show_spinner=False)
def metrics(data):
    return calculate_metrics(data)


@st.cache_data(max_entries=10, show_spinner=False)
def map_output(data, view):
    return render_analysis_map(data, view)


@st.cache_data(max_entries=10, show_spinner=False)
def sheet_output(data, question, findings):
    return build_analysis_sheet(data, question, findings)


def identity(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, default=str).encode()
    ).hexdigest()


def metric_cards(data):
    rows = metrics(data)
    for col, (mid, label, definition) in zip(
        st.columns(4),
        [
            ("M-AREA", "Study area", "Local projected study boundary"),
            (
                "M-BUILDING-COVER",
                "Mapped building coverage",
                "Union of clipped footprints / study area",
            ),
            (
                "M-GREEN-COVER",
                "Mapped green coverage",
                "Eligible polygon union; excludes point trees",
            ),
            (
                "M-ROAD-LENGTH",
                "Road centreline length",
                "Clipped source lines; separate carriageways retained",
            ),
        ],
    ):
        r = next(r for r in rows if r["Metric_ID"] == mid)
        with col.container(border=True, key="metric-card-"+mid):
            st.caption(label)
            value = (
                "Unavailable"
                if r["value"] is None
                else f"{r['value']:,.1f} {r['unit']}"
            )
            st.markdown(f"### {value}")
            st.caption(r["status"].capitalize() + " · " + definition)
    with st.expander("Methods, source tags and coverage limitations"):
        st.caption(
            "OSM mapped features, not confirmed facility counts. Empty layers do not establish physical absence. Source IDs are deduplicated; area unions avoid overlap double counting."
        )
        st.dataframe(
            [{**r, "value": str(r["value"])} for r in rows], use_container_width=True
        )
        st.json(inspect_dataset(data))


LABELS = {
    "Site overview": "Site Overview",
    "Figure-ground": "Figure–Ground",
    "Road hierarchy": "Streets & Pedestrian Infrastructure",
    "Green and water": "Green & Water",
    "Services": "Services",
}
EXPLAIN = {
    "Site overview": "Mapped features within one consistent study boundary.",
    "Figure-ground": "Dark footprints against unbuilt space. Unbuilt space includes roads, courtyards and water; access is unknown.",
    "Road hierarchy": "Mapped road hierarchy and pedestrian infrastructure; sidewalk quality requires street evidence.",
    "Green and water": "Mapped green polygons, trees and water. Missing mapping does not establish physical absence.",
    "Services": "Mapped service features retain polygon geometry. Counts describe OSM IDs, not confirmed facilities.",
}


def render(data, section=None, presentation=False):
    key = identity(data)
    if st.session_state.get("analysis_identity") != key:
        st.session_state.analysis_identity = key
        st.session_state.pop("spatial_agent_result", None)
    result = st.session_state.get("spatial_agent_result", {})
    findings = result.get("findings", [])
    if section in (None, "Analysis Maps"):
        st.header("Analysis Maps")
        metric_cards(data)
        view = st.selectbox(
            "Analytical map", list(VIEWS), format_func=lambda v: LABELS[v]
        )
        st.caption(EXPLAIN[view])
        try:
            output = map_output(data, view)
            st.image(output["png"], use_container_width=True)
            for col, (fmt, blob) in zip(st.columns(2), output.items()):
                col.download_button(
                    f"Download {view} {fmt.upper()}",
                    blob,
                    f"{view}.{fmt}",
                    mime="image/svg+xml" if fmt == "svg" else "image/png",
                )
        except Exception:
            st.error("Map export failed. Geographic data downloads remain available.")
    if section in (None, "AI Agent"):
        st.header("AI Agent")
        preset = st.selectbox(
            "Question preset",
            [
                "Describe the site's urban form.",
                "Examine mapped greenery and open spaces.",
                "Examine the distribution of mapped services.",
                "Identify locations needing pedestrian evidence.",
            ],
        )
        question = st.text_area(
            "Urban question", value=preset, key="spatial_question_" + preset
        )
        st.session_state.board_question = question
        with st.expander("AI settings and request budget"):
            maximum = st.number_input(
                "Maximum Gemini requests per AI run",
                min_value=1,
                max_value=3,
                value=3,
                step=1,
            )
            confirmed = st.checkbox(
                "Owner confirms this project has billing disabled and the configured Flash-Lite model has free quota.",
                key="spatial_free_gate",
            )
            st.caption(
                "At most two planning turns plus reserved synthesis, six tool executions. A one-call budget permits synthesis only. Free quota is project-specific. No retries or model fallback."
            )
        if presentation:
            st.info(
                "Presentation Mode · saved results only. Live AI actions are disabled."
            )
        if st.button("Run AI Analysis", disabled=presentation or not confirmed):
            try:
                with st.status(
                    "Executing selected tools and synthesizing evidence…", expanded=True
                ) as status:
                    new = run_agent(
                        data,
                        question,
                        server_key(st.secrets),
                        os.environ.get("URBANLENS_MODEL", DEFAULT_MODEL),
                        int(maximum),
                    )
                    new["question"] = question
                    # Keep the previous successful run when a new run fails before producing useful results.
                    if (
                        any(t["status"] == "failed" for t in new["trace"])
                        and not new["findings"]
                        and result
                    ):
                        new["findings"] = result.get("findings", [])
                        new["artifacts"] = {
                            **result.get("artifacts", {}),
                            **new.get("artifacts", {}),
                        }
                        new["question"] = result.get("question", question)
                        new["evidence_needed"] = (
                            "Latest AI attempt stopped. Earlier validated findings and their original question are retained for this dataset."
                        )
                        st.session_state.spatial_agent_result = new
                        result = new
                        findings = new["findings"]
                    else:
                        st.session_state.spatial_agent_result = new
                        result = new
                        findings = new["findings"]
                        st.session_state.pop("agent_last_failure", None)
                    status.update(
                        label="Analysis complete"
                        if not any(t["status"] == "failed" for t in new["trace"])
                        else "Analysis stopped · successful evidence retained",
                        state="complete",
                    )
                st.rerun()
            except GeminiUnavailable as error:
                st.error(str(error))
        failure = st.session_state.get("agent_last_failure")
        if failure:
            st.error(failure["summary"])
        if result:
            for t in result.get("trace", []):
                with st.container(border=True):
                    st.markdown(
                        f"**{t['tool'].replace('_', ' ').title()}** · {t['status']}"
                    )
                    st.caption(t.get("purpose", ""))
                    if t["status"] == "failed":
                        st.error(f"{t.get('error_category', 'agent')}: {t['summary']}")
                    else:
                        st.text(t["summary"][:350])
            if result.get("limit_reached"):
                st.warning(
                    "Execution limit reached; supported partial results retained."
                )
            for f in findings:
                with st.container(border=True):
                    st.markdown(f"**{f['Finding_ID']} · {f['claim']}**")
                    st.caption(
                        f"{f['classification']} · Evidence: {', '.join(f['references'])}"
                    )
                    st.write("Confidence: " + f["confidence"])
                    st.write("Limitations: " + f["limitations"])
                    st.write("Verify: " + f["verification"])
            if result.get("evidence_needed"):
                st.info(result["evidence_needed"])
            for warning in result.get("withheld", []):
                st.warning(warning)
            st.caption(
                "References establish provenance; they do not prove a claim true. Unlocated evidence stays in this list."
            )
            with st.expander("Located feature review"):
                import folium, html
                from shapely.geometry import shape
                from streamlit_folium import st_folium

                lookup = {
                    f["properties"]["osm_id"]: f
                    for f in features(data, list(data["layers"]))
                }
                m = folium.Map(location=data["metadata"]["coordinates"], zoom_start=16)
                for f in findings:
                    for ref in f["references"]:
                        if ref in lookup:
                            p = shape(lookup[ref]["geometry"]).representative_point()
                            folium.Marker(
                                [p.y, p.x],
                                popup=html.escape(
                                    f"{ref}: {f['claim']} | OSM | Verify: {f['verification']}"
                                ),
                            ).add_to(m)
                st_folium(m, key="review_map", height=350, returned_objects=[])
    if section in (None, "Analysis Board"):
        st.header("Analysis Board")
        question = result.get("question") or st.session_state.get("board_question", "")
        st.caption("A3 landscape · spatial analysis remains exportable without AI")
        try:
            sheet = sheet_output(data, question, findings)
            st.image(sheet["png"], use_container_width=True)
            for col, (fmt, blob) in zip(st.columns(2), sheet.items()):
                col.download_button(
                    "Download A3 sheet " + fmt.upper(),
                    blob,
                    "urban_lens_A3." + fmt,
                    mime="application/pdf" if fmt == "pdf" else "image/png",
                )
        except Exception:
            st.error(
                "Analysis board export failed. Reduce text or dataset size and try again."
            )
