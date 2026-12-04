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
