import html
import json


import folium
import streamlit as st
from shapely.geometry import mapping
from streamlit_folium import st_folium


from .spatial import (
    ATTRIBUTION,
    COLORS,
    RADII,
    SpatialError,
    exports,
    extract,
    geocode,
    geojson,
    study_area,
    transform,
)


@st.cache_data(ttl=3600, max_entries=20)
def cached_extract(lat, lon, radius):
    return extract(lat, lon, radius)


def render():
    st.header("Site Workspace")
    st.caption("Version 4.2 · Select site → Extract data → Explore → Ask AI → Export")
    st.session_state.setdefault("spatial_site", (30.04444, 31.23583))
    lat, lon = st.session_state.spatial_site
    st.session_state.setdefault("spatial_name", "Tahrir Square")
    name = st.text_input("Site name", key="spatial_name")
    with st.form("coordinates"):
        left, right = st.columns(2)
        a = left.number_input(
            "Latitude", value=lat, min_value=-80.0, max_value=84.0, format="%.6f"
        )
        b = right.number_input(
            "Longitude", value=lon, min_value=-180.0, max_value=180.0, format="%.6f"
        )
        if st.form_submit_button("Select coordinates"):
            st.session_state.spatial_site = (a, b)
            lat, lon = a, b
    import os

    if not os.environ.get("URBANLENS_GEOCODER_URL"):
        st.caption(
            "Place search is not configured. Select a point on the map or enter coordinates; the owner can configure search in server settings."
        )
    with st.form("place_search"):
        query = st.text_input("Place name")
        if st.form_submit_button("Search place") and query.strip():
            try:
                st.session_state.search_results = geocode(query)
                if not st.session_state.search_results:
                    st.info("No matching places found.")
            except SpatialError as error:
                st.error(str(error))
    if st.session_state.get("search_results"):
        results = st.session_state.search_results
        choice = st.selectbox(
            "Search results",
            range(len(results)),
            format_func=lambda i: results[i]["display_name"],
        )
        if st.button("Select search result"):
            item = results[choice]
            try:
                selected = (float(item["lat"]), float(item["lon"]))
                study_area(*selected, 500)
                lat, lon = selected
                st.session_state.spatial_site = selected
                st.rerun()
            except (ValueError, KeyError):
                st.error(
                    "This search result has unsupported coordinates. Choose another result."
                )
    radius = st.select_slider(
        "Study radius (metres)", options=RADII, value=500, key="study_radius"
    )
    boundary, _project, unproject, _crs = study_area(lat, lon, radius)
    st.write(
        f"{name} · {lat:.6f}, {lon:.6f} · {radius} m · {boundary.area:,.0f} m² · {boundary.area / 10000:.2f} ha"
    )
    refresh = st.checkbox("Refresh cached data on next extraction")
    if st.button("Extract Urban Data", type="primary"):
        try:
            with st.spinner("Collecting OSM features and clipping to the study area…"):
                if refresh:
                    cached_extract.clear(lat, lon, radius)
                dataset = cached_extract(lat, lon, radius)
            st.session_state.session_origin = "live"
            st.session_state.spatial_data = {
                **dataset,
                "metadata": {**dataset["metadata"], "site_name": name},
            }
        except SpatialError as error:
            st.error(str(error))
    data = st.session_state.get("spatial_data")
    if data and (
        data["metadata"]["coordinates"] != [lat, lon]
        or data["metadata"]["radius_m"] != radius
    ):
        st.warning(
            f"Previous site dataset (stale selection): {data['metadata'].get('site_name', 'Saved site')} · {data['metadata']['extracted_at']}. Selected coordinates/radius differ."
        )

        def return_to_saved():
            st.session_state.spatial_site = tuple(data["metadata"]["coordinates"])
            st.session_state.spatial_name = data["metadata"].get(
                "site_name", "Saved site"
            )
            st.session_state["study_radius"] = data["metadata"]["radius_m"]

        st.button("Return to extracted site", on_click=return_to_saved)
    m = folium.Map(location=[lat, lon], zoom_start=16, tiles="OpenStreetMap")
    folium.Marker([lat, lon], tooltip=html.escape(name)).add_to(m)
    folium.GeoJson(
        mapping(transform(unproject, boundary)),
        name="Selected study boundary",
        style_function=lambda f: {"color": "#333333", "fillOpacity": 0.04, "weight": 2},
    ).add_to(m)
    if data:
        folium.GeoJson(
            data["metadata"]["boundary"],
            name="Extracted study boundary",
            style_function=lambda f: {
                "color": "#666666",
                "dashArray": "5,5",
                "fillOpacity": 0,
            },
        ).add_to(m)
        for layer, features in data["layers"].items():
            group = folium.FeatureGroup(name=f"{layer} ({len(features)})", show=True)
            for f in features:
                props = f["properties"]
                popup = folium.Popup(
                    "<pre>"
                    + html.escape(json.dumps(props, ensure_ascii=False, indent=2))
                    + "</pre>",
                    max_width=350,
                )
                feature = folium.GeoJson(
                    f,
                    style_function=lambda f, c=COLORS[layer]: {
                        "color": c,
                        "fillColor": c,
                        "fillOpacity": 0.45,
                        "weight": 3,
                    },
                    marker=folium.CircleMarker(
                        radius=4, color=COLORS[layer], fill=True
                    ),
                    tooltip=props["osm_id"],
                )
                feature.add_child(popup)
                feature.add_to(group)
            group.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    result = st_folium(
        m,
        height=620,
        use_container_width=True,
        returned_objects=["last_clicked"],
        key="site_map",
    )
    click = result.get("last_clicked")
    if click and click != st.session_state.get("last_site_click"):
        st.session_state.last_site_click = click
        try:
            study_area(click["lat"], click["lng"], radius)
            st.session_state.spatial_site = (click["lat"], click["lng"])
            st.rerun()
        except SpatialError as error:
            st.error(str(error))
    st.caption(ATTRIBUTION)
    with st.expander("Layer legend"):
        for layer, color in COLORS.items():
            st.markdown(
                f'<span style="color:{color}">■</span> {layer}', unsafe_allow_html=True
            )
    if data:
        layers = data["layers"]
        st.subheader("Extracted data overview")
        counts = {
            "Buildings": len(layers["Buildings"]),
            "Road features": len(
                {
                    f["properties"]["osm_id"]
                    for key in ["Primary roads", "Secondary roads", "Local roads"]
                    for f in layers[key]
                }
            ),
            "Pedestrian features": len(layers["Pedestrian"]),
            "Green areas": sum(
                f["properties"]["geometry_type"] in {"Polygon", "MultiPolygon"}
                for f in layers["Green"]
            ),
            "Education": len(layers["Education"]),
            "Healthcare": len(layers["Healthcare"]),
            "Transportation": len(layers["Transportation"]),
            "Mapped services": len(
                {
                    f["properties"]["osm_id"]
                    for key in [
                        "Education",
                        "Healthcare",
                        "Commercial",
                        "Other services",
                        "Transportation",
                        "Parking",
                    ]
                    for f in layers[key]
                }
            ),
        }
        cols = st.columns(4)
        for i, (label, count) in enumerate(counts.items()):
            cols[i % 4].metric(label, count)
        st.caption(
            "Counts are mapped OSM features, not physical facilities or unique named streets. A feature may appear in multiple layers."
        )
        with st.expander("Data completeness and source"):
            st.json(data["metadata"])
            st.write(
                "Empty layers: " + ", ".join(k for k, v in layers.items() if not v)
            )
            st.write(
                "Buildings without mapped height: "
                + str(
                    sum(
                        "height" not in f["properties"]["tags"]
                        for f in layers["Buildings"]
                    )
                )
            )
            st.write(
                "Buildings without mapped levels: "
                + str(
                    sum(
                        "building:levels" not in f["properties"]["tags"]
                        for f in layers["Buildings"]
                    )
                )
            )
        csv_data, zip_data = exports(data)
        st.download_button(
            "Download all layers ZIP", zip_data, "urban_lens_spatial.zip"
        )
        st.download_button(
            "Download feature attributes CSV",
            csv_data,
            "urban_lens_attributes.csv",
            "text/csv",
        )
        for layer, features in layers.items():
            if features:
                st.download_button(
                    "Download " + layer + " GeoJSON",
                    geojson(features, data["metadata"]),
                    layer + ".geojson",
                    "application/geo+json",
                )
