# Aircraft engine diagnostic intelligence

This repository contains a synthetic aircraft-engine dataset and engineering prototype. It is unsuitable for real aircraft maintenance, airworthiness decisions, or operational limits. Product requirements are in [AGENTS.md](AGENTS.md), and completion status is in the [Phase 1 report](reports/phase_acceptance/phase_01.md) and [Phase 2 report](reports/phase_acceptance/phase_02.md).

The fleet generator creates 50 aircraft and 100 engines, with paired aircraft operating conditions, phenomenological fault effects, maintenance records, normalized telemetry, and separate evaluation data. The present simulator is a bounded demonstration model, not a validated thermodynamic digital twin. The native N-CMAPSS units are unverified. The five-minute historical samples and independent ten-second synthetic windows have different evidence semantics. The simplified fault and uncertainty models have the limitations listed in the acceptance reports.

## Reproduction

Run from the repository root with Python 3.10 or later. This downloads a 2.45 GB file from an independent mirror and checks it against the mirror's published SHA-256. The download's equivalence to NASA's original and its redistribution terms remain unverified.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python scripts/acquire.py
.venv/bin/python scripts/inspect_hdf5.py data/raw/N-CMAPSS_DS02-006.h5 --output evaluation/ground_truth/ncmapss_inspection.json
.venv/bin/python scripts/normalization_experiment.py
.venv/bin/python scripts/build_catalogues.py
.venv/bin/python scripts/generate_fleet.py
.venv/bin/python scripts/generate_windows.py
.venv/bin/python scripts/build_contracts.py
.venv/bin/python scripts/generate_documentation.py
.venv/bin/python scripts/build_document_index.py
.venv/bin/python scripts/validate_documentation.py
.venv/bin/python scripts/review_phase2_examples.py
.venv/bin/python scripts/calibrate_diagnostics.py
.venv/bin/python scripts/build_diagnostic_rules.py
.venv/bin/python scripts/run_diagnostics.py
.venv/bin/python scripts/validate_diagnostics.py
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python -m pytest -q
```

The fleet generator automatically enriches its maintenance records and refuses to overwrite `data/processed/fleet_v1` or `evaluation/ground_truth/fleet_v1`. The window and diagnostic generators refuse to overwrite their existing outputs. Move an existing output aside before regenerating. Generated data and the source dataset are ignored by Git and need regeneration or separate preservation in a new environment. The original native-data export scripts remain available for research staging but are not required by the fleet generator.

## Layout and access

`simulator/model.py` contains the fault and causal primitives. `engineering/` contains versioned component, sensor, fault, maintenance-task, causal and schema definitions. `data/processed/fleet_v1` holds operational aircraft, engine, flight, telemetry, maintenance and reference-model data. `evaluation/ground_truth/fleet_v1` holds simulation labels, causal state, validation summaries and internal plots. Directory separation is a workflow boundary rather than a security boundary.

`simulator.access.FleetAccess` provides aircraft and engine lookup, cutoff-filtered flights and maintenance, bounded engine telemetry windows and a bounded fleet-reference query. Telemetry uses a 300-second interval and a UTC calendar synthesized independently of native sample timing. Reference calibration availability before 2022 is an explicit synthetic-scenario assumption. The inventory's engine age and accumulated cycles are baseline metadata at the beginning of the generated history; represented historical cycles are additional. `FleetAccess.engine_context_at` calculates age and completed represented cycles at a selected cutoff. It rejects dates before the first represented flight.

The eight documentation families are stored as authored Markdown and section records under `documentation/`. `documentation_tools.retrieval.DocumentationIndex` provides FTS5 search and exact section retrieval with effective-date and applicability filtering. Build the local index using `scripts/build_document_index.py`; it is generated and ignored by Git. See `documentation/evidence_citations.md` for exact citation shapes and the synthetic interval evaluator.

`FleetAccess.diagnostics()` opens the Phase 3 operational diagnostic interface. Its 100 restricted declarative rules run against historical five-minute telemetry. `diagnostics.evidence.assemble` provides bounded, cutoff-aware evidence packages and assesses the three synthetic interval conditions. An active sample event represents the latest observed unresolved condition, not proof of continuous behavior between observations. Historical episodes without observed recovery remain `historical_unresolved` rather than being described as resolved. Counterfactual ten-second windows are excluded from historical diagnostics.

## Phase 4: local engineering workstation

The local FastAPI/React workstation provides fleet and aircraft navigation, engine events, five-minute telemetry and completed-flight trends, maintenance records, revision-aware manuals, evidence inspection, workflow state and hosted investigations. All content and actions are synthetic and unsuitable for actual aircraft maintenance, airworthiness or operating decisions. No active event does not establish engine health. The underlying simulator is NASA-informed, not an independently validated digital twin.

From the repository root, using Python 3.10+ and Node.js 20+:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
npm --prefix web ci
npm --prefix web run build
cp .env.example .env
# Edit .env locally and set HF_TOKEN. Never commit it.
.venv/bin/python scripts/prepare_application.py
.venv/bin/python scripts/start_application.py
```

Open http://127.0.0.1:8000. The server binds to loopback. Live model calls need internet and Hugging Face Inference Providers access; the local dashboard and previously completed compatible caches do not. `.env` is read by the backend only. Configure `HF_MODEL` and `HF_PROVIDER` if the default `Qwen/Qwen3-Next-80B-A3B-Instruct` with `fastest` routing is unavailable. The provider chosen by automatic routing is not independently identified by this application. `/api/readiness` separately reports generated-data and inference-configuration readiness without displaying credentials; configuration alone does not guarantee provider access. `/docs` lists the actual API routes.

On Windows PowerShell, equivalent commands are:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
npm --prefix web ci
npm --prefix web run build
Copy-Item .env.example .env
# Edit .env and set HF_TOKEN locally.
.\.venv\Scripts\python.exe scripts\prepare_application.py
.\.venv\Scripts\python.exe scripts\start_application.py
```

The preparation script checks existing files and does not overwrite an existing fleet or diagnostic directory. If no fleet is present it downloads the pinned 2.45 GB independently hosted source, checks its recorded SHA-256 and builds the operational fleet; it builds the missing documentation index and diagnostics. Source equivalence to NASA's original file, native units and redistribution terms remain unverified. If a directory is incomplete or an index is stale, preserve and move it aside explicitly before retrying. Preparation does not require the optional independent ten-second scenario windows. For an alternative environment, synthetic `data/processed/fleet_v1` and `data/processed/diagnostics_v1` may be copied locally; rebuild the documentation index with `.venv/bin/python scripts/build_document_index.py`. Do not redistribute the source dataset without establishing the applicable rights. Local application state and genuine cached investigations reside in the ignored `data/processed/application.sqlite`; copy it only if its contents may be transferred, and preserve it together with matching evidence and application versions.

The workstation calls the existing cutoff-aware evidence and citation utilities. `application/tools.py` exposes only scoped, validated read-only analysis and retrieval functions; it provides no shell, arbitrary SQL, general filesystem or network tool. The provider uses a bounded structured tool-request protocol. Outputs must pass schema, citation and structured fact checks. A backend-built fact registry renders exact verified values, units, comparisons and source records; models may attach qualitative interpretations to those fact identifiers. Unbound numerical prose and maintenance summaries remain conservatively withheld, unsupported task suggestions are filtered, and unrelated maintenance citations are removed from hypothesis support and contradiction lists. These guardrails cannot verify every qualitative claim. An engineer must inspect the underlying records. Only the deterministic interval assessment can make an interval available, and no interval authorizes continued flight.

For a browser development server, run the backend as above and `npm --prefix web run dev` in a second terminal. The Vite server proxies `/api` to port 8000. API, data and frontend verification commands and actual limitations are in [the Phase 4 acceptance report](reports/phase_acceptance/phase_04.md); the actual case walkthrough is in [the demonstration guide](documentation/demo_guide.md).

## Portable investigation cache

The verified-fact investigation contract is versioned independently of earlier cached investigations. Its cache key includes the current evidence fingerprint, cutoff, model/provider configuration, prompt, tool and evidence implementation. Earlier incompatible results are not silently reused. Each displayed fact is built from operational evidence and can be opened; semantic correctness of every qualitative model interpretation is not automatically provable.

To export current compatible completed hosted investigations and their stored computations and conversation messages without exporting the token or raw dataset:

```sh
.venv/bin/python scripts/portable_cache.py export data/processed/stabilization_cache.json --include-messages
```

The export uses exclusive file creation and refuses to overwrite an existing snapshot. Review any conversation messages for information you do not want to transfer. Copy the JSON file to the deployment laptop alongside the corresponding generated synthetic fleet/diagnostic artifacts, authored project files and documentation index. After preparing those artifacts on the laptop, import with:

```sh
.venv/bin/python scripts/portable_cache.py import data/processed/stabilization_cache.json
```

On PowerShell replace `.venv/bin/python` with `.\.venv\Scripts\python.exe` and use `scripts\portable_cache.py`. The import validates the snapshot checksum, current evidence and implementation compatibility, source citations, fact associations and scoped computations before transactional insertion. It rejects incompatible snapshots. The checksum is not a digital signature: an untrusted third party can alter a file and recompute its checksum, and the import cannot independently prove that a third-party snapshot came from a genuine hosted call. Do not import untrusted snapshots. The local dashboard and imported compatible results remain available without `HF_TOKEN` or internet; regeneration and new chat turns require both.
