# URBAN LENS AI

**Presentation edition:** URBAN LENS — Spatial Intelligence for Architectural Decisions. Use **Site Workspace → Analysis Maps → AI Agent → Analysis Board**; the seven-module **Image Analysis** workflow remains available. The default theme is light stone/emerald. **Presentation & saved sessions** in the sidebar saves/restores a validated JSON analysis and disables live actions in Presentation Mode. A separate **Synthetic Demo** is explicitly labelled in the interface and board. Read [FINAL_PRESENTATION_HANDOFF.md](FINAL_PRESENTATION_HANDOFF.md) for launch, verification and a five-minute demo sequence.

The spatial agent now selects batches of tools: at most two planning calls followed by a reserved final synthesis call, at most three Gemini requests and six tool executions. The configured model and existing free-quota gate are retained. Ordinary navigation/downloads make no extraction or model requests.

**V4.2:** Spatial Analysis now computes auditable metrics, renders five geographic map views (PNG/SVG), exports a landscape A3 sheet (PDF/PNG), and offers an explicit bounded Gemini tool run. Maps and metrics work without an API key. Read [V4_2_HANDOFF.md](V4_2_HANDOFF.md) for definitions, execution limits, tests and known limitations. Image Analysis retains its one-request workflow.

Version 4.1 adds **Spatial Analysis**, the default workspace, alongside the existing **Image Analysis** workflow. Select a location on the map, enter coordinates, or configure place search; choose a 100–1000 m radius and click **Extract Urban Data**. No Gemini request is made by spatial extraction. Read [SPATIAL_V4_1.md](SPATIAL_V4_1.md) for configuration, dataset architecture, verification results and limitations. Future workspaces are labelled upcoming.

Analysis V2 adds location cues, evidence tags, cross-view support notes, diagnosis-linked recommendations, and a concise on-site verification list. Use [ANALYSIS_V2_QA.md](ANALYSIS_V2_QA.md) for the team QA checklist, same-pack V1/V2 comparison, and presentation outline. The bundled sample remains synthetic and illustrative; no recorded real-case output is bundled. Live results are labelled separately in the app.

If a live model response omits a street card or cites a nonexistent finding, the app shows supported partial results and marks incomplete modules. It never creates replacement evidence or references. The original response stays in the current session and can be downloaded for private review with the server key redacted; it is not written to GitHub or logs.

A student urban-analysis application using Python + Streamlit; one private GitHub repository can deploy to Streamlit Community Cloud. Image Analysis analyzes manually uploaded images. A Google Maps URL is reference text only and is never fetched. Full Report makes one structured Gemini request for all seven modules; a single module makes one request. Image Analysis defaults to Demo, which makes zero API requests.

## Run locally

Use Python 3.12 or newer. From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

Default **Demo** loads a saved, fictional teaching case from `sample_case/synthetic_case.json`. Its input manifest is text descriptions, not photographs or a real map. Every demo result is visibly labelled as saved and synthetic. Do not present it as site evidence. For a live case, use approved, non-sensitive images that the team may share with Google; [Gemini Free Tier content may be used to improve Google products](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite).

## Live mode and zero-cost gate

The owner must check the project's current [Gemini model and Free Tier rate limits](https://aistudio.google.com/rate-limit), confirm that billing is disabled, and confirm that the configured image-capable Flash-Lite model has free quota. The default is `gemini-3.5-flash-lite`, which [accepts image input and structured text output](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) and [has Free Tier input and output pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite). Availability is project-specific and may change. If the project is ineligible, keep using Demo; do not enable billing for this MVP.

Set `GEMINI_API_KEY` **only** in Streamlit server-side Secrets or a local environment variable. Example local PowerShell session:

```powershell
$env:GEMINI_API_KEY = "your-key-here"
```

Optional single model override: `$env:URBANLENS_MODEL = "gemini-3.5-flash-lite"`. The app accepts only a Flash-Lite model ID and never switches models automatically. Do not put a key in GitHub, browser code, or logs. Upload and page reload make no model request. Only **Analyze** sends one request. A missing key, exhausted quota, denied project, unavailable model, or malformed response stops with an error. There is no retry, fallback, web or maps API call, or paid image generation. Images are reduced in memory before the explicit request; the app does not save uploads to the repository.

## Evidence and review

Upload SAT and MAP when available, optionally POI and up to five STREET images. Name the site and record each image's source or attribution. The app shows missing recommended inputs and permits partial findings. Ratings follow the prompt rubric: **Strong** for visibly continuous or clear conditions, **Mixed** for both supportive and obstructive evidence, **Weak** for visible obstruction or discontinuity, and **Insufficient evidence** when the feature is not visible. Findings carry image ID, direct evidence, interpretation, and limitation. Modules 06 and 07 cite earlier finding IDs; invalid references block the response. Running either alone requires earlier results for the same input fingerprint in the current Streamlit session or a Full Report first. Changing the site or images clears those results.

Diagrams are conceptual and not to scale. A teammate can upload a reviewed schematic figure-ground, movement diagram, or annotated problems map with source and review note. Without adequate spatial evidence, the app uses a table and asks for manual review. It does not draw footprints or pins. Select a STREET image for Module 07's copy-ready Flow prompt; a teammate can upload a reviewed After image for a labelled Before/After view. Record corrections in the app; the Markdown download includes them. Reviewed image files are listed in the report but must be saved separately by the team.

## Nine-person one-week workflow

| Member | Ownership |
| --- | --- |
| 1 | Site-data checklist, permissions/attribution, sample case |
| 2 | `modules/01_urban_morphology.md` |
| 3 | `modules/02_land_use.md` |
| 4 | `modules/03_mobility_connectivity.md` |
| 5 | `modules/04_walkability.md` |
| 6 | `modules/05_greenery_public_spaces.md` |
| 7 | `modules/06_urban_diagnosis.md` and `modules/07_urban_design_recommendations.md` |
| 8 | Visualization brief, reviewed diagrams, reviewed Before/After assets |
| 9 | Shared code in `urbanlens/`, `app.py`, tests, integration and deployment |

Day 1: member 1 gathers an approved sample case and checklist. Days 2–3: members 2–7 edit prompts and compare outputs. Day 4: member 8 reviews visual assets. Days 5–6: member 9 integrates, tests, and deploys after the owner handles account and secrets setup. Day 7: one live request, one prompt-only change, and handoff review.

Prompt change workflow: **edit a file in GitHub web → create branch → open PR → reviewer merges to `main` → the same deployed app updates**. Keep shared code separate from prompt files. The current deployed build may take a little time to refresh after a merge; [Community Cloud watches the selected branch](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).

Change log template (copy into each PR):

```text
First output:
Error found (image ID / finding ID):
Prompt change (module file and wording):
Verified result (same input, what improved):
Reviewer:
```

## Private GitHub and Streamlit Community Cloud handoff

1. Owner creates one **private** GitHub repository and pushes these files to `main`. Do not commit `.streamlit/secrets.toml` or `.env`; both are ignored.
2. Owner connects the repository to [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud), selects branch `main`, entrypoint `app.py`, and keeps app sharing private. Private repository access requires the owner to have repository admin permission and grant the applicable GitHub access.
3. In Community Cloud **App settings → Secrets** (or deployment Advanced settings), owner enters `GEMINI_API_KEY = "..."` as a server-side secret. [Streamlit's Secrets guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management) explains this setting. Owner verifies the app remains private; [private app viewing uses sign-in or emailed links](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app). Share only with intended teammates. This handoff does not create accounts or invite people.
4. Open the deployed app in Demo first. Do not select Live until the owner has checked disabled billing and current model quota. Community Cloud currently limits private apps per account; check [sharing limits](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app) before planning more deployments.

## Checks to run after deployment

- [ ] Demo: click Analyze, confirm **SAVED SYNTHETIC DEMO RESULT**, seven sections, and Markdown download. Confirm no Gemini usage increase.
- [ ] Live: owner confirms billing disabled and quota, adds a key in Secrets, uploads one approved non-sensitive case, clicks Analyze **once**, and checks image IDs, evidence, cross-references, and quota usage. Record any error without the key.
- [ ] Prompt-only change: edit one `modules/*.md` file in GitHub web on a branch, open PR, have a reviewer merge to `main`, wait for the same app to update, rerun the approved case once, and record first output, error, change, verified result.

## Local verification

```powershell
python -m pytest -q
```

Tests cover prompt file loading, missing inputs, saved demo and Markdown export, reference validation, one structured request with a mock transport, and missing-key/quota error paths. Streamlit AppTest covers the Demo screen and missing-input guidance. No live Gemini call or deployment is part of this repository's tests.
