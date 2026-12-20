# Spatial Analysis · Version 4.1

## Run and configuration

Use the existing README setup (`python -m pip install -r requirements.txt`, then `python -m streamlit run app.py`). Python 3.12+ is required. Dependencies use binary wheels; no system GDAL installation is required. On Community Cloud retain `app.py` as entry point and existing Gemini Secrets. This branch has not been deployed or tested on Linux/Community Cloud.

Spatial Analysis opens at Tahrir Square (30.04444, 31.23583), radius 500 m. Set coordinates, click the map, or search after configuring a geocoder. Click **Extract Urban Data** to collect data. Layer visibility changes and reruns do not call Overpass. Ordinary basemap tile requests still occur in the browser. Image Analysis remains accessible in the sidebar with all seven modules and its existing Demo/Live gates.

Optional server environment variables (top-level Streamlit Secrets also become environment variables on restart):

| Variable | Default / purpose |
| --- | --- |
| `URBANLENS_OVERPASS_URL` | `https://overpass-api.de/api/interpreter` |
| `URBANLENS_GEOCODER_URL` | Empty; configure a Nominatim-compatible search endpoint deliberately |
| `URBANLENS_OSM_USER_AGENT` | `UrbanLensAI/4.1 (student GIS desktop application)`; replace with an identifying application name and public maintainer contact before shared use |

For public Nominatim, the owner must first read and accept its [usage policy](https://operations.osmfoundation.org/policies/nominatim/) and deliberately configure `https://nominatim.openstreetmap.org/search`. Searches occur only on form submission, never as autocomplete; repeated normalized queries are cached in process memory. A process-wide lock spaces requests to an endpoint by at least 1.1 seconds (5 seconds for Overpass). The public-service configuration is suitable only for a small single-process student app, not multiple replicas or bulk extraction. Use a suitable hosted/self-hosted endpoint if usage grows. Place searches and selected coordinates are sent to their configured public service; do not send sensitive site information. No paid key is required.

Successful spatial results are cached for one hour, at most 20 coordinate/radius combinations. **Refresh cached data on next extraction** bypasses the selected cache entry only when Extract is clicked. Failed requests retain the previous successful session dataset. When the selected location or radius changes, old data stays visibly labelled stale, with its own dashed extracted boundary and metadata. Downloads still describe that extracted site. No automatic retries or fallback endpoints are used. Connection/read timeouts are 10/90 seconds; responses exceeding 30 MB stop with guidance to reduce radius.

## Reusable dataset architecture

- `urbanlens/spatial.py`: service access, rate limiting, geocoding, projected study boundary, OSM conversion/classification, clipping and exports. Independent of Streamlit and Gemini.
- `urbanlens/spatial_ui.py`: session/cache orchestration, site controls, Folium layers, dashboard, completeness and downloads.
- `app.py`: workspace routing; the existing image workflow remains intact.
- `tests/test_spatial.py`: local geometry fixtures, mocked service failures and Streamlit session tests. Existing image regression tests select Image Analysis explicitly.

The dataset contains `layers` (WGS84 clipped GeoJSON features), `original_features` (unclipped converted geometries), `source` (raw Overpass JSON), and `metadata` (metric study area, local UTM CRS, boundary, timestamp, source, attribution and warnings). Each feature retains its OSM type/ID and all source tags. Polygon `area_m2` is **clipped area**, calculated in the local projected CRS. Heights and levels are displayed only as mapped tags; they are never inferred.

OSM nodes, ways and multipolygon relations are assembled by osm2geojson. Shapely validates/repairs geometries and intersects them with a 256-segment local UTM buffer. IDs are deduplicated before classification; a feature may legitimately appear in multiple thematic layers. Counts therefore describe mapped features, not unique real-world facilities or named streets. Green-area cards count polygon features; the Green map layer also includes mapped trees and tree rows. Original source data is retained even when geometry cannot be constructed.

Download individual available layers as WGS84 GeoJSON, unique feature attributes as CSV, or a ZIP with all available layers, CSV, metadata, original geometries and raw OSM source. CSV tags are JSON text; interpret them as source attributes. Attribution is embedded in GeoJSON/ZIP metadata and visible in the app: [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright).

## Verification and limitations

Baseline: 23 existing tests passed on `analysis-v2` at `e1fc3b0` (Analysis-v3), which contains the previous validation and partial-report handling. Development branch: `feature/v4-spatial-engine`. No commit, push, merge or deployment performed.

One controlled real Overpass extraction at Tahrir Square, radius 250 m, succeeded on 2026-12-19. Study area: 196,329.83 m² / 19.633 ha; CRS EPSG:32636. Returned 67 building features, 71 road features (9 primary, 8 secondary, 54 local), 30 pedestrian features, 19 green features including points, 2 education, 1 healthcare, 18 commercial, 12 transportation, 2 parking, 8 other services and 4 land-use features. Water was empty. No conversion warnings were reported. These counts are an observation of OSM at extraction time, not a completeness assessment or facility inventory. No Gemini quota was consumed.

Local browser verification confirmed workspace navigation, default Spatial controls and embedded map controls, and Image Analysis opening in Demo. The real extraction was exercised through the Python service layer; full extracted-layer interaction has not been manually checked in a browser. No live geocoder request was made.

Automated verification: **39 tests passed**, including all 23 existing regression tests and 16 spatial cases covering coordinate validation, projected buffer area, clipping, duplicate IDs, relation holes, absent heights, empty/malformed datasets, invalid geometry repair, timeout/HTTP failures, rate limiting, geocoder cache, session retention/staleness, and CSV/GeoJSON/ZIP output. `ty check urbanlens/spatial.py urbanlens/spatial_ui.py` and Ruff checks for the new files passed. Local environment: Windows, Python 3.14, Streamlit 1.68, Folium 0.20, streamlit-folium 0.28.1, Shapely 2.2, PyProj 3.8, osm2geojson 0.3.2. Automated tests use fixtures/mocks and consume no live API quota.

Known limits:

- OSM coverage and attributes vary. Empty layers do not establish physical absence. There is no fabricated quality score.
- Overpass bounding-box selection can miss large enclosing polygons or crossing ways with no member nodes in the query bounds. Boundary coverage needs human review.
- Two distinct OSM IDs can describe the same physical facility. Only identical type/ID duplicates are removed; no speculative spatial deduplication is performed.
- Geometry assembly depends on available OSM members. Invalid geometry repairs are flagged; unusable geometry is omitted from analysis, with raw source retained.
- UTM selection supports latitude −80 to 84. Polar and antimeridian study areas need a future dedicated strategy.
- Public endpoints may reject or time out on dense locations. Use a smaller radius or retry manually later. Cache and rate limits are process-local and reset on server restart.
- Browser basemap tiles and map component assets require connectivity. No offline tile store, CAD output, diagram generation or AI spatial reasoning is implemented in 4.1.

For Version 4.2, first add reviewed coverage diagnostics and robust boundary acquisition, then reproducible network/area metrics with explicit definitions and fixture-based tests. Build architectural diagrams and CAD export as separate consumers of this dataset after those calculations are verified.
